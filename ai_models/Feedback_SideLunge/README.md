# Side Lunge AI Feedback System

## 개요

MIADatasetOfficial의 3D 관절 데이터(`.npy`)를 기반으로 사이드 런지 자세를 분석하고,
Rule-based 피드백 + Isolation Forest 이상 탐지를 결합한 하이브리드 피드백 시스템.

공통 점수 엔진(`scores/engine.py`)과 프로파일(`scores/profiles/side_lunge.json`)을 통해
100점 만점 채점을 수행한다. (칼로리는 백엔드에서 MET 기반으로 계산)

---

## 데이터 형식

| 항목 | 값 |
|------|-----|
| 경로 | `MIADatasetOfficial/train/Subject{0-9}/SideLunges/{frame_id}/joints3d.npy` |
| Shape | `(30, 49, 3)` — 30 temporal frames, 49 joints, 3D 좌표 |
| 관절 순서 | VIBE/OpenPose 49-joint (첫 25개가 OpenPose body joints) |
| 좌표계 | Y 음수=위, Y 양수=아래, 값 범위 약 [-1, +1] |
| 사용 프레임 | 중앙 프레임 (index 15) |

### 주요 관절 인덱스 (OpenPose)

```
0=Nose, 1=Neck, 2=RShoulder, 3=RElbow, 4=RWrist
5=LShoulder, 6=LElbow, 7=LWrist, 8=MidHip
9=RHip, 10=RKnee, 11=RAnkle, 12=LHip, 13=LKnee, 14=LAnkle
22=RBigToe, 23=RSmallToe, 24=RHeel
19=LBigToe, 20=LSmallToe, 21=LHeel
```

### 데이터셋 규모

- 총 10명 (Subject0~Subject9), 1,299 프레임
- Subject0: 488 / Subject1~5,9: 80 / Subject6: 81 / Subject7: 88 / Subject8: 162

---

## 파이프라인 구조

```
1. label_side_lunge_3d.py    — 특징 추출, 위상 분류, rep 카운팅
2. batch_extract_side_lunge.py — 전체 Subject 일괄 특징 추출 → CSV
3. train_anomaly_side_lunge.py — 위상별 Isolation Forest 학습
4. inference_side_lunge_3d.py  — 하이브리드 추론 (Rule + Anomaly)
5. score_runner_side_lunge.py  — 점수 환산
```

---

## 파일 설명

### 핵심 모듈

| 파일 | 역할 |
|------|------|
| `label_side_lunge_3d.py` | 3D 관절 기반 특징 추출, 위상 분류, rep 카운팅, 플래그 판정 |
| `bridge_cam_side_lunge.py` | **실시간 웹캠 피드백** (MediaPipe → 분석 → 오버레이) |
| `batch_extract_side_lunge.py` | 전체 Subject 일괄 처리 → `file_csv/all_frames_side_lunge.csv` |
| `train_anomaly_side_lunge.py` | 위상별 Isolation Forest + StandardScaler 학습 |
| `inference_side_lunge_3d.py` | Rule-based 피드백 + 이상 탐지 결합 추론 |
| `score_runner_side_lunge.py` | 공통 엔진으로 점수 환산 |

### 공통 모듈 (scores/)

| 파일 | 역할 |
|------|------|
| `scores/engine.py` | 공통 점수 엔진 (severity 계산, rep/set 점수) |
| `scores/profiles/side_lunge.json` | 사이드 런지 전용 프로파일 (슬롯, 임계값, 가중치) |

### 생성 파일

| 경로 | 내용 |
|------|------|
| `models/anomaly_{START,BOTTOM,MID}.pkl` | 위상별 Isolation Forest 모델 |
| `models/scaler_{START,BOTTOM,MID}.pkl` | 위상별 StandardScaler |
| `file_csv/all_frames_side_lunge.csv` | 전체 1,299 프레임 특징 데이터 |
| `file_csv/labels_*_hybrid.csv` | 프레임별 하이브리드 추론 결과 |
| `file_csv/rep_*_hybrid.csv` | rep별 요약 |
| `scores/results/*_side_lunge_score.json` | 점수 환산 결과 JSON |

---

## 위상(Phase) 정의

```
START → RIGHT_DESCENT → RIGHT_BOTTOM → RIGHT_ASCENT → START
      → LEFT_DESCENT  → LEFT_BOTTOM  → LEFT_ASCENT  → START
```

| 위상 | 조건 | 설명 |
|------|------|------|
| **START** | 양쪽 무릎 >= 145° | 직립 자세, 체중 중앙 |
| **DESCENT** | START→BOTTOM 사이 | 하강 중 (내전근 스트레치) |
| **BOTTOM** | 이동 측 무릎 <= 120° | 최저점 (rep 판정 anchor) |
| **ASCENT** | BOTTOM→START 사이 | 상승 중 (지면 밀기) |

### Rep 카운팅

**RIGHT 1회 + LEFT 1회 = 1 rep**

- Half-rep: 한쪽만 완료 (화면에 `[R done]` 또는 `[L done]` 표시)
- 양쪽 모두 완료 시 rep 카운트 증가

### 방향 감지

- 양쪽 무릎 각도 비교 → 더 구부러진 쪽이 이동 측(Moving Side)
- `LEFT`: 왼쪽 무릎이 더 구부러짐
- `RIGHT`: 오른쪽 무릎이 더 구부러짐
- `NONE`: 양쪽 차이 < 5° (START 자세)

---

## 특징(Feature) 8가지

| Feature | 설명 | 계산 방식 |
|---------|------|-----------|
| `knee_angle_moving` | 이동 측 무릎 각도 | 고관절-무릎-발목 3D 각도 |
| `knee_angle_opposite` | 반대 측 무릎 각도 | 고관절-무릎-발목 3D 각도 |
| `forward_lean` | 상체 전방 기울기 | 목-중심고관절 벡터와 수직축 사이 각도(rad) |
| `knee_over_toe` | 무릎 돌출 | 무릎 Z좌표 - 발끝 Z좌표 (정규화) |
| `pelvis_level` | 골반 수평도 | 좌우 고관절 Y좌표 차이 |
| `weight_shift` | 체중 이동 | 좌우 발목 중점 대비 중심고관절 X 편차 |
| `heel_lift` | 뒤꿈치 들림 | (기준 뒤꿈치-발목 Y차) - (현재 뒤꿈치-발목 Y차) |
| `opposite_knee_bend` | 반대 측 무릎 구부림 | 반대 측 무릎 각도 (degree) |

---

## 임계값 (데이터 기반 보정)

1,299 프레임 분석 결과 기반으로 설정:

| 파라미터 | 값 | 비고 |
|----------|-----|------|
| `STANDING_THRESH` | 145.0° | 직립 판정 (초기 155 → 145로 완화) |
| `BOTTOM_THRESH` | 120.0° | 런지 최저점 판정 |
| `FORWARD_LEAN_MAX` | 0.75 rad | 직립 평균 0.18, 런지 평균 0.64, p90=0.82 |
| `KNEE_OVER_TOE_MAX` | 0.10 | 무릎 발끝 초과 허용치 |
| `PELVIS_LEVEL_MAX` | 0.20 | 직립 평균 0.06, 런지 평균 0.14, p90=0.20 |
| `OPPOSITE_KNEE_BEND` | 145.0° | 반대 다리 최소 각도 |
| `HEEL_LIFT_MAX` | 0.03 | 뒤꿈치 들림 허용치 |
| `ROM_BOTTOM_BAD` | 120.0° | 가동범위 부족 기준 |

---

## 점수 시스템 (5-슬롯)

100점 만점, 최저 30점 보장. 슬롯별 `severity(0~1) × weight × 70` 만큼 감점.

| 슬롯 | 오류 항목 | 가중치 | 임계값 | 방향 | 위상 필터 |
|------|-----------|--------|--------|------|-----------|
| 1 | 상체 기울임 (`forward_lean`) | 0.35 | 0.75 | above | BOTTOM, MID |
| 2 | 무릎 돌출 (`knee_over_toe`) | 0.25 | 0.10 | above | BOTTOM, MID |
| 3 | 골반 불균형 (`pelvis_level`) | 0.20 | 0.20 | above | 전체 |
| 4 | 반대쪽 다리 구부림 (`opposite_knee_bend`) | 0.12 | 145.0° | below | BOTTOM |
| 5 | 가동범위 부족 (`rom`) | 0.08 | flex_bad=120, ext_bad=145 | - | 전체 |

### MET (Metabolic Equivalent)

- Side Lunge MET: **4.0**
- 백엔드에서 `MET × 체중(kg) × 운동시간(h)` 공식으로 칼로리 계산

---

## 이상 탐지 모델

위상별 Isolation Forest (sklearn):

| 위상 | 학습 데이터 수 | 파라미터 |
|------|---------------|----------|
| START | 1,004 | n_estimators=200, contamination=0.05 |
| BOTTOM | 66 | n_estimators=200, contamination=0.05 |
| MID | 229 | n_estimators=200, contamination=0.05 |

입력: 8개 Feature → StandardScaler → Isolation Forest → 이상 여부 + 점수

---

## 사용법

### 0. 실시간 카메라 피드백 (권장)

```bash
python bridge_cam_side_lunge.py            # 웹캠 (기본 카메라)
python bridge_cam_side_lunge.py 1          # 카메라 인덱스 1
python bridge_cam_side_lunge.py video.mp4  # 영상 파일
```

조작:
- `q`: 종료
- `r`: rep 카운터 리셋

화면 표시:
- 좌측 상단: Rep 수, 위상(START/MID/BOTTOM), 방향(LEFT/RIGHT), 무릎 각도
- 품질 체크: 상체/무릎/골반/반대다리/뒤꿈치 OK/NG
- 우측 상단: 실시간 오류 경고 메시지
- 하단: 무릎 각도 게이지 바

### 1. 일괄 특징 추출

```bash
python batch_extract_side_lunge.py
```

### 2. 이상 탐지 모델 학습

```bash
python train_anomaly_side_lunge.py
```

### 3. 하이브리드 추론

```bash
python inference_side_lunge_3d.py <subject_sidelunges_path>
# 예: python inference_side_lunge_3d.py ../MIADatasetOfficial/train/Subject1/SideLunges
```

### 4. 점수 환산

```bash
python score_runner_side_lunge.py <subject_sidelunges_path> [--weight 70]
# 예: python score_runner_side_lunge.py ../MIADatasetOfficial/train/Subject1/SideLunges --weight 75
```

### Python 환경

```
C:/Users/SSAFY/miniforge3/envs/mia2/python.exe
```

필요 패키지: `numpy`, `pandas`, `scikit-learn`, `opencv-python`, `mediapipe`

---

## 테스트 결과

### Subject1 (13 reps)

- 점수 범위: 82.0 ~ 100.0
- 세트 평균: 93.8점
- 주요 감점: 상체 기울임, 무릎 돌출

### Subject5 (10 reps)

- 점수 범위: 86.9 ~ 98.3
- 세트 평균: 94.3점
- 주요 감점: 상체 기울임

---

## 아키텍처 비교: Dumbbell Curl vs Side Lunge

| 항목 | Dumbbell Curl | Side Lunge |
|------|---------------|------------|
| 데이터 형식 | JSON (3D points) | npy (VIBE 49-joint) |
| 관절 체계 | 이름 기반 (RElbow 등) | 인덱스 기반 (OpenPose 순서) |
| 위상 | EXT → FLEX → EXT | START → BOTTOM → START |
| 방향 | 단측 (R/L 고정) | 양측 (프레임별 자동 감지) |
| 오류 슬롯 | 5개 (팔꿈치 고정, 손목 회전 등) | 5개 (상체 기울임, 무릎 돌출 등) |
| ROM 기준 | flex_bad=80, ext_bad=150 | flex_bad=120, ext_bad=145 |
| 점수 엔진 | 공통 (engine.py) | 공통 (engine.py) |
