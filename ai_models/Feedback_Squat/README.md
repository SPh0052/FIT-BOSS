# 스쿼트 자세 피드백 AI 모델

실시간 카메라로 스쿼트 자세를 분석하고 피드백을 제공하는 AI 모델입니다.

---

## 목차

1. [개요](#개요)
2. [Phase 정의](#phase-정의)
3. [피드백 항목](#피드백-항목)
4. [파일 구조](#파일-구조)
5. [설치 방법](#설치-방법)
6. [사용 방법](#사용-방법)
7. [학습 데이터](#학습-데이터)

---

## 개요

### 주요 기능

- **Phase 분류**: 스쿼트 동작을 5단계로 분류 (READY → DOWN → BOTTOM → UP → FINISH)
- **실시간 피드백**: 6가지 자세 오류를 실시간으로 감지하고 피드백 제공
- **Rep 카운팅**: 자동으로 반복 횟수 카운트
- **하이브리드 모델**: Rule-based + Isolation Forest 이상 탐지

### 기술 스택

- **관절 추출**: MediaPipe Pose (33개 관절)
- **좌표 변환**: MediaPipe → VIBE 49관절 형식
- **이상 탐지**: Isolation Forest (scikit-learn)
- **점수 환산**: 공통 engine.py 활용

---

## Phase 정의

스쿼트 동작을 5개 Phase로 구분합니다.

| Phase | 설명 | 무릎 각도 기준 | 주요 체크 사항 |
|-------|------|----------------|----------------|
| **READY** | 시작 자세 (서있는 상태) | ≥ 160° | 기준 자세 설정 |
| **DOWN** | 하강 구간 (엉덩이 뒤로 빼며 내려감) | 100° ~ 160° | 고관절 선행, 허리 중립 |
| **BOTTOM** | 최저점 (전환점) | ≤ 100° | 깊이 평가, 자세 안정 |
| **UP** | 상승 구간 (발로 밀며 일어남) | 100° ~ 160° | 무릎 정렬, 대칭성 |
| **FINISH** | 마무리 (완전히 일어남) | ≥ 160° | Rep 종료 판정 |

### Phase 흐름

```
READY → DOWN → BOTTOM → UP → FINISH → (다음 Rep)
```

---

## 피드백 항목

총 6가지 자세 오류를 감지하고 피드백을 제공합니다.

### 1. 상체 과도하게 숙임

- **측정 방식**: Neck→MidHip 벡터의 수평/수직 비율
- **임계값**: > 0.55
- **피드백**: "과도하게 상체를 앞으로 숙이지 않도록 주의해주세요."

### 2. 허리 꺾임 (등 굽음)

- **측정 방식**: 어깨-힙-무릎 각도
- **임계값**: < 160°
- **피드백**: "허리가 꺾이지 않도록 가슴을 펴고, 코어에 힘을 주세요."

### 3. 허리 과신전

- **측정 방식**: 어깨-힙-무릎 각도
- **임계값**: > 195°
- **피드백**: "허리를 세운다고 과도하게 꺾지 마세요."

### 4. 엉덩이 과도하게 뒤로

- **측정 방식**: hip-ankle 수평거리 / 다리길이 비율
- **임계값**: > 0.35
- **피드백**: "엉덩이를 너무 뒤로 빼지 말아 주세요."

### 5. 발 들림

- **측정 방식**: 발꿈치/발끝 Y좌표 변화 감지
- **임계값**: 발꿈치 > 0.025, 발끝 > 0.02
- **피드백**: "발이 지면에서 떨어지지 않도록 해주세요."

### 6. 무릎 안쪽 모임 (Knee Valgus)

- **측정 방식**: 무릎 간격 / 발목 간격 비율
- **임계값**: < 0.85
- **피드백**: "일어날 때 무릎이 안으로 모이지 않도록 해주세요."
- **특이사항**: UP 구간(일어날 때)에서 특히 중요

---

## 파일 구조

```
Feedback_Squat/
├── README.md                      # 이 파일
├── label_squat_3d.py             # 핵심 분석 로직 (Phase, Feature, Rep)
├── inference_squat_3d.py         # 하이브리드 추론 (Rule + Anomaly)
├── score_runner_squat.py         # 점수 환산 스크립트
├── train_anomaly_squat.py        # Isolation Forest 학습
├── batch_extract_squat.py        # 데이터 일괄 추출
├── mediapipe_to_vibe.py          # MediaPipe → VIBE 변환
├── realtime_squat_feedback.py    # 실시간 카메라 피드백 (메인)
├── models/                        # 학습된 모델 저장
│   ├── anomaly_READY.pkl
│   ├── scaler_READY.pkl
│   ├── anomaly_DOWN.pkl
│   ├── scaler_DOWN.pkl
│   ├── anomaly_BOTTOM.pkl
│   ├── scaler_BOTTOM.pkl
│   ├── anomaly_UP.pkl
│   └── scaler_UP.pkl
└── file_csv/                      # CSV 결과 저장
    ├── all_frames_squat.csv       # 학습 데이터
    └── labels_*_hybrid.csv        # 추론 결과

../scores/profiles/
└── squat.json                     # 점수 프로파일
```

---

## 설치 방법

### 1. 필수 패키지 설치

```bash
pip install opencv-python mediapipe numpy pandas scikit-learn
```

### 2. 데이터셋 준비 (학습용)

MIADatasetOfficial 데이터셋 필요:

```
MIADatasetOfficial/
└── train/
    ├── Subject0/
    │   └── Squat/
    │       ├── 0/joints3d.npy
    │       ├── 1/joints3d.npy
    │       └── ...
    ├── Subject1/
    └── ...
```

---

## 사용 방법

### 방법 1: 실시간 카메라 피드백 (권장)

```bash
cd Feedback_Squat
python realtime_squat_feedback.py
```

**화면 구성:**
- 상단: Phase, Rep 카운트, 무릎 각도
- 중앙: 실시간 피드백 메시지 (최대 3개)
- 하단: 카메라 영상 + 스켈레톤

**사용 팁:**
1. 전신이 카메라에 잡히도록 위치 조정
2. 처음에 서있는 자세(READY)를 잡아 기준 자세 설정
3. 스쿼트 시작
4. 종료: `q` 키

### 방법 2: 기존 데이터 추론

```bash
# 하이브리드 추론 (Rule + Anomaly)
python inference_squat_3d.py <Subject_Squat_폴더_경로>

# 예시
python inference_squat_3d.py ../MIADatasetOfficial/train/Subject0/Squat
```

**출력:**
- `file_csv/labels_Subject0_Squat_hybrid.csv` (프레임별)
- `file_csv/rep_Subject0_Squat_hybrid.csv` (Rep별)

### 방법 3: 점수 환산

```bash
python score_runner_squat.py <Subject_Squat_폴더_경로> --weight 70

# 예시
python score_runner_squat.py ../MIADatasetOfficial/train/Subject0/Squat --weight 70
```

**출력:**
- 콘솔: Rep별 점수, 피드백, 칼로리
- `scores/results/Subject0_squat_score.json`

**점수 예시:**
```
=======================================================
  스쿼트 점수 리포트
=======================================================

[Rep 1] 88.7점  (누적 0.34 kcal)
  [오류1] 상체 과도하게 숙임: 심각도 37%, 감점 5.2점
  [오류2] 허리 꺾임: 심각도 40%, 감점 5.6점
  [오류6] 무릎 안쪽 모임: 심각도 4%, 감점 0.4점

-------------------------------------------------------
세트 점수: 91.9점 (5회 완료)
최고 Rep 3: 95.7점 / 최저 Rep 1: 88.7점
가장 빈번한 오류: 허리 꺾임 (총 감점 21.3)
소모 칼로리: 1.70 kcal (체중 70.0kg, MET 5.0, 약 18초)
```

---

## 학습 데이터

### 데이터 추출

```bash
# 1. 모든 Subject의 Squat 데이터에서 feature 추출
python batch_extract_squat.py ../MIADatasetOfficial/train
```

**결과:**
- `file_csv/all_frames_squat.csv` 생성
- 1,288개 프레임 (Subject0~9)
- Phase 분포: DOWN(50%), READY(25%), UP(19%), BOTTOM(3%), FINISH(2%)

### 모델 학습

```bash
# 2. Phase별 Isolation Forest 모델 학습
python train_anomaly_squat.py
```

**결과:**
- `models/anomaly_{PHASE}.pkl` 생성 (4개 Phase)
- `models/scaler_{PHASE}.pkl` 생성
- Contamination: 5% (이상치 비율)
- 학습 샘플:
  - READY: 321개
  - DOWN: 643개
  - BOTTOM: 42개
  - UP: 247개

**학습 통계 예시:**
```
=== Phase: DOWN ===
  Rows: 643
  Valid rows (after dropna): 643
  Anomalies detected: 33 (5.1%)
  Score range: [-0.7128, -0.3775]
  Feature stats:
    knee_angle_avg: mean=147.14, std=13.52
    forward_lean: mean=0.38, std=0.27
    knee_valgus: mean=1.13, std=0.25
    ...
```

---

## 주요 함수 설명

### label_squat_3d.py

| 함수 | 설명 |
|------|------|
| `get_knee_angles(frame)` | 양쪽 무릎 각도 계산 |
| `classify_phase_with_context()` | Context 기반 Phase 분류 |
| `compute_features()` | 피드백용 Feature 계산 (10가지) |
| `compute_flags()` | Feature → Boolean 플래그 변환 |
| `count_reps_with_context()` | Rep 카운팅 |

### mediapipe_to_vibe.py

| 함수 | 설명 |
|------|------|
| `convert_mediapipe_to_vibe49()` | MediaPipe 33 → VIBE 49 변환 |
| `normalize_to_3d_meters()` | 픽셀 → 3D 미터 단위 정규화 |

### realtime_squat_feedback.py

| 클래스/메서드 | 설명 |
|---------------|------|
| `RealtimeSquatFeedback` | 실시간 피드백 클래스 |
| `.process_frame()` | 한 프레임 처리 |
| `.generate_feedback()` | 피드백 메시지 생성 |
| `.draw_overlay()` | 화면 오버레이 |
| `.run()` | 메인 실행 루프 |

---

## 개발 히스토리

### 2026-01-30

- ✅ Phase 정의 및 분류 로직 구현
- ✅ 6가지 피드백 항목 구현
- ✅ 데이터 추출 (1,288 프레임)
- ✅ Isolation Forest 모델 학습 (4개 Phase)
- ✅ 추론 및 점수 환산 스크립트
- ✅ 실시간 카메라 연동

---

## 참고 자료

### 관련 파일

- `../scores/engine.py`: 점수 환산 공통 엔진
- `../scores/profiles/squat.json`: 스쿼트 점수 프로파일
- `../camera/pose_extractor.py`: 공용 카메라 모듈

### 데이터셋

- **MIADatasetOfficial**: VIBE 49관절 형식 (joints3d.npy)
- **MediaPipe**: 실시간 33관절 추출

---

## 문제 해결

### 카메라가 열리지 않을 때

```python
# camera_index 변경
feedback = RealtimeSquatFeedback(camera_index=1)
```

### 모델이 없다는 에러

```bash
# 모델 학습 먼저 실행
python batch_extract_squat.py ../MIADatasetOfficial/train
python train_anomaly_squat.py
```

### 관절이 제대로 인식되지 않을 때

- 조명 밝게
- 전신이 카메라에 잡히도록
- 배경 단순하게
- 카메라 해상도 확인

---

## 라이선스

MIT License

---

## 작성자

Claude Code (2026-01-30)
