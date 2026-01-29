# 0128 오전 작업 정리

## 1. 데이터 구조 파악

### 2D JSON (`only_2d_441_472/`)
- **1,439개 JSON 파일**, 45개 그룹 × 32개 파일 (ID 441~472)
- 각 파일: **16 프레임, 5개 카메라 뷰(view1~5)**, 25개 관절의 2D 좌표 (x, y)
- 그룹 구분: `바벨_덤벨_{번호}__{Day}_{날짜}_{성별}__{세션}-{파일ID}.json`

### 3D JSON (별도 보유)
- 동일 구조 (`frames` 배열, 16 프레임)
- 뷰 구분 없이 단일 `pts` 객체에 **24개 관절의 3D 좌표 (x, y, z)**

### 핵심 발견: 16 프레임은 연속이 아니다
- img_key: `0000001, 0000003, 0000005, ...0000031` (2프레임 간격)
- **프레임 간 팔꿈치 각도가 60~110도씩 진동** (ex. 150° → 64° → 72° → 160°)
- 양팔 동시에, 모든 뷰에서 동일 패턴 → 키포인트 노이즈가 아님
- **1 JSON = 여러 rep의 키프레임을 듬성듬성 샘플링한 것**
- 약 4~7 reps 분량이 16프레임에 압축됨

---

## 2. 2D 기반 분석의 문제점

### `label_curl_view2.py` 원본 설계
- view2 (우상 대각) 카메라, Right arm 기준
- 이동평균(MA5) 스무딩 → 연속 phase 추적 (히스테리시스)
- open(160°↑) → close(62°↓) → open 복귀 시 1 rep 카운트

### 문제
| 항목 | 원인 |
|------|------|
| MA5 스무딩 | 비연속 키프레임에 적용 시 극단값을 평탄화 → 각도 범위 [28~166°]가 [92~150°]로 왜곡 |
| Phase 미감지 | 스무딩된 각도가 open/close 임계값에 도달 못함 → rep 0개 감지 |
| 전체 파일 영향 | 1,431개 파일 중 98.1%가 동일 문제 (avg frame diff > 40°) |

---

## 3. 3D 기반 재설계: `label_curl_3d.py`

### 변경 사항
| 항목 | 기존 (2D) | 신규 (3D) |
|------|-----------|-----------|
| 입력 | view2 2D (x, y) | 3D (x, y, z), 뷰 구분 없음 |
| 스무딩 | MA5 (왜곡 발생) | 없음 (원본 사용) |
| Phase 분류 | 히스테리시스 기반 연속 추적 | **프레임 독립 분류** (EXT/CURL/MID) |
| 각도 계산 | 2D 내적 | 3D 내적 |
| 거리 계산 | 2D 유클리드 | 3D 유클리드 |
| Rep 카운트 | open→close→open 사이클 | **EXT→CURL→EXT 전환 감지** |

### Phase 분류 기준 (3D 각도)
- **EXT** (팔 펴짐): 140° 이상
- **CURL** (팔 접힘): 100° 이하
- **MID** (중간): 100° ~ 140°

### 피드백 Feature (5종)
1. **elbow_drift**: 팔꿈치 위치 이동량 (기준 자세 대비 3D 거리)
2. **shoulder_hike**: 어깨 으쓱 (y축 상승량)
3. **upper_arm_swing_angle**: 상완 들림 각도 (MidHip→Shoulder→Elbow)
4. **wrist_angle**: 손목 중립 (Elbow→Wrist→Palm 각도)
5. **spine_tilt**: 척추 기울기 (MidHip→Neck 벡터의 수직 대비 비율)

### 품질 플래그
- `elbow_fixed`: 팔꿈치 고정 여부 (drift ≤ 5.0)
- `no_shrug`: 어깨 으쓱 없음 (hike ≤ 3.0, CURL에서만 체크)
- `wrist_neutral`: 손목 중립 (angle ≥ 155°)
- `spine_neutral`: 척추 중립 (tilt ≤ 0.20)

### ROM 판정 (rep 단위)
- 수축 OK: 최소 각도 ≤ 80°
- 이완 OK: 최대 각도 ≥ 150°

---

## 4. 테스트 결과 (`D12-3-456-3d.json`)

### Frame Labels
```
Frame  0: 159.7° EXT  rep=0  elbow_ok=1  shrug_ok=1
Frame  3:  57.6° CURL rep=0  elbow_ok=0  shrug_ok=0
Frame  4: 166.1° EXT  rep=1  elbow_ok=1  shrug_ok=1
Frame  7: 159.5° EXT  rep=2  elbow_ok=1  shrug_ok=1
Frame 10: 162.7° EXT  rep=3  elbow_ok=1  shrug_ok=1
Frame 12: 170.1° EXT  rep=4  elbow_ok=1  shrug_ok=1
```

### Rep Summary
| Rep | min_angle | max_angle | ROM OK | 비고 |
|-----|-----------|-----------|--------|------|
| 1 | 86.8° | 166.1° | X | 수축 부족 |
| 2 | 71.8° | 159.5° | O | 정상 |
| 3 | 54.4° | 162.7° | O | 정상 |
| 4 | 159.8° | 170.1° | X | 마무리 구간 |

→ **4 reps 감지**, rep별 ROM 및 자세 품질 판정 정상 동작 확인

---

## 5. 출력 파일

| 파일 | 위치 |
|------|------|
| `label_curl_3d.py` | `Feedback/` |
| `labels_*_3d.csv` | `Feedback/file_csv/` |
| `rep_*_3d.csv` | `Feedback/file_csv/` |

---

## 6. 하이브리드 시스템 구축 (이상 탐지 + 규칙 기반)

### 배경
- 규칙 기반만으로는 고정 임계값의 한계 (체형/유연성 차이 미반영)
- AI Hub 데이터 = 대부분 정상 자세 → 라벨링 없이 이상 탐지 적용 가능

### 접근법: Isolation Forest (Phase별 학습)
- EXT/CURL/MID 각 phase마다 정상 범위가 다르므로 **별도 모델 학습**
- 7개 feature 사용: elbow_angle, elbow_drift, shoulder_hike, upper_arm_swing_angle, wrist_angle, spine_tilt, torso_sway
- contamination = 0.05 (5%를 이상치로 가정)

### 파이프라인

```
1,439개 3D JSON
      │
      ▼
batch_extract_3d.py ──→ all_frames_3d.csv (23,024행)
      │
      ▼
train_anomaly.py ──→ models/ (Phase별 Isolation Forest + Scaler)
      │
      ▼
inference_curl_3d.py ──→ 하이브리드 추론 (규칙 플래그 + anomaly_score + is_anomaly)
```

### 학습 결과
| Phase | 학습 데이터 | 이상치 감지 |
|-------|------------|------------|
| EXT   | 13,034행   | 652 (5.0%) |
| CURL  | 6,826행    | 342 (5.0%) |
| MID   | 3,164행    | 159 (5.0%) |

### 하이브리드 추론 테스트 (`D04-1-441-3d.json`)
- **6 reps 감지** (3D 데이터)
- 모든 프레임 `is_anomaly=0` (정상 데이터이므로 기대대로)
- 규칙 기반: Rep 2 수축 부족, Rep 6 마무리 구간 감지
- 새로운 사용자가 비정상 자세 입력 시 `is_anomaly=1` + 규칙 세부 피드백 출력

---

## 7. 출력 파일 구조

```
Feedback/
├── label_curl_view2.py       # (구) 2D 규칙 기반 (view2)
├── label_curl_3d.py          # 3D 규칙 기반 (단독 사용 가능)
├── batch_extract_3d.py       # 전체 배치 feature 추출
├── train_anomaly.py          # Isolation Forest 학습
├── inference_curl_3d.py      # 하이브리드 추론 (규칙 + 이상 탐지)
├── 0128_morning.md           # 작업 정리
├── only_2d_441_472/          # 2D JSON 1,439개
├── only_3d_441_472/          # 3D JSON 1,439개
├── models/
│   ├── anomaly_EXT.pkl       # EXT phase Isolation Forest
│   ├── anomaly_CURL.pkl      # CURL phase Isolation Forest
│   ├── anomaly_MID.pkl       # MID phase Isolation Forest
│   ├── scaler_EXT.pkl        # EXT StandardScaler
│   ├── scaler_CURL.pkl       # CURL StandardScaler
│   ├── scaler_MID.pkl        # MID StandardScaler
│   └── feature_cols.txt      # feature 컬럼 순서
└── file_csv/
    ├── all_frames_3d.csv     # 전체 학습 데이터 (23,024행)
    ├── labels_*_3d.csv       # 규칙 기반 결과
    ├── rep_*_3d.csv           # 규칙 기반 rep 요약
    ├── labels_*_hybrid.csv   # 하이브리드 결과
    └── rep_*_hybrid.csv      # 하이브리드 rep 요약
```

### 사용법
```bash
# 새 파일 추론
python inference_curl_3d.py <input_3d.json>

# 모델 재학습 (데이터 추가 시)
python batch_extract_3d.py
python train_anomaly.py
```

---

## 8. 다음 할 일
- 임계값 튜닝 (EXTENDED_THRESH, CURLED_THRESH, ELBOW_DRIFT_MAX 등)
- 마무리 구간 EXT-only rep 필터링 로직 추가
- 실시간 카메라 연동 시 3D 변환 파이프라인 연결
- 운동 종류 확장 (스쿼트, 숄더프레스 등)
