
# 🏋️‍♂️ FIT-BOSS : Marker-less AI Fitness Gamification Platform

![Banner](https://capsule-render.vercel.app/api?type=waving&color=gradient&customColorList=FF9966,FF5E62,FF8E53&height=300&section=header&text=FIT-BOSS&fontSize=80&fontColor=ffffff&desc=LEVEL%20UP%20YOUR%20REAL%20LIFE&descSize=25&fontAlign=50&fontAlignY=40)

<div align="center">

**"운동의 고통을 게임의 쾌감으로 승화하다"** 별도의 웨어러블 장비 없이, 웹캠 하나로 즐기는 **초개인화 AI 홈트레이닝 & 보스 레이드** 서비스

[![Vue.js](https://img.shields.io/badge/Vue.js-3.5-4FC08D?style=for-the-badge&logo=vue.js&logoColor=white)](https://vuejs.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.95-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Unity](https://img.shields.io/badge/Unity-2022.3-000000?style=for-the-badge&logo=unity&logoColor=white)](https://unity.com/)
[![MediaPipe](https://img.shields.io/badge/MediaPipe-0.10-005571?style=for-the-badge&logo=google&logoColor=white)](https://developers.google.com/mediapipe)
[![Redis](https://img.shields.io/badge/Redis-7.0-DC382D?style=for-the-badge&logo=redis&logoColor=white)](https://redis.io/)
[![Jenkins](https://img.shields.io/badge/Jenkins-CI%2FCD-D24939?style=for-the-badge&logo=jenkins&logoColor=white)](https://www.jenkins.io/)

[🎥 시연 영상 보러가기](https://youtu.be/yZyt_5UgfM4) | [📄 상세 기술 문서(Team Notion)](https://www.notion.so/FIT-BOSS-2e9e7d24dc8481998a18e48e77eddb3b) | [🚀 배포 사이트 **2월 13일 폐쇄**](https://i14e102.p.ssafy.io)

</div>

---

## 📅 프로젝트 개요

- **진행 기간**: 2026.01.06 ~ 2026.02.14 (6주)
- **팀 구성**: SSAFY 14기 E102팀 (Backend 3, Frontend 2, Unity 1)
- **주요 목표**: 기존 홈트레이닝의 지루함을 **실시간 상호작용(Interaction)**과 **게이미피케이션(Gamification)**으로 해결하고, **AI 기반 개인화**를 통해 전문적인 피드백을 제공합니다.

---

## ✨ Key Features (핵심 기능)

### 1. ⚡ Real-time AI Motion Analysis Engine
> **"0.1초의 지연도 허용하지 않는 초저지연 분석"**
- **Marker-less Tracking**: MediaPipe를 활용해 별도 장비 없이 33개 관절 좌표를 3D로 실시간 추출 (60fps 유지)
- **Dual-Model Inference**:
    - **Transformer (EMG Prediction)**: 영상 데이터만으로 근육 활성도(좌/우 독립)를 정밀 예측
    - **LSTM (Error Detection)**: "팔꿈치 전방 이동", "반동 사용" 등 미세한 자세 오류를 실시간 분류
- **Visual Feedback**: 사용자의 웹캠 위에 AI 스켈레톤과 운동 가이드를 오버레이하여 직관적인 코칭 제공

### 2. 🎮 Immersive Unity Boss Raid
> **"나의 땀방울이 강력한 마법 공격으로"**
- **Cross-Platform Sync**: 웹(Vue.js)에서의 운동 데이터가 Redis Pub/Sub을 통해 유니티(Unity) 게임 서버로 **ms 단위 동기화**
- **Dynamic Combat System**:
    - 운동 정확도(Accuracy)와 근활성도(EMG)에 따라 `Low` / `Medium` / `High` / `Finisher` 등급의 차별화된 타격 이펙트 발동
- **Seamless UX**: 웹에서 버튼 클릭 시 `Deep Link`를 통해 설치된 게임 클라이언트를 자동으로 실행하고 세션을 연결

### 3. 🧬 Hyper-Personalized AI (MuscleSync)
> **"나보다 내 몸을 더 잘 아는 AI"**
- **Calibration Pipeline**: ESP32 EMG 센서를 활용한 초기 10회 학습으로 사용자별 고유 근육 신호 패턴 추출
- **Adaptive AI (LoRA Style)**: 사용자별 가중치 어댑터(Adapter)를 생성하여, 범용 모델 위에 **개인별 맞춤 보정 레이어** 적용
- **Hot-Reloading**: 서비스 중단 없이 Redis 이벤트를 통해 개인화 모델을 실시간으로 교체/적용

---

## 🏗️ System Architecture

**Event-Driven Architecture**를 채택하여 AI 연산 부하를 분산하고 실시간성을 극대화했습니다.

```mermaid
graph TD
    User[User (Browser)] -->|HTTPS/WebSocket| Nginx
    Nginx -->|Static| Vue[Vue.js Frontend]
    Nginx -->|API| API[FastAPI Backend]
    
    subgraph "Real-time Processing Core"
        API -->|Enqueue Frame| Redis[(Redis Message Broker)]
        AI[AI Runner Service] -->|Dequeue Frame| Redis
        AI -->|Inference Result| Redis
        Redis -->|Pub/Sub| Vue
    end
    
    subgraph "Gamification Layer"
        Redis -->|Pub/Sub (Damage)| Unity[Unity Game Client]
    end
    
    subgraph "IoT & Calibration"
        ESP32[ESP32 EMG Sensor] -->|WebSocket| API
        API -->|Calibration Data| DB[(MySQL)]
    end

```

### 🔄 Data Flow Pipeline

1. **Input**: 프론트엔드 `requestAnimationFrame`으로 캡처한 프레임 → WebSocket 전송
2. **Buffering**: Redis `List` 구조를 활용한 비동기 버퍼링으로 트래픽 스파이크 대응
3. **Processing**: AI Runner가 백그라운드에서 GPU 가속을 통해 추론 수행 (Transformer + LSTM)
4. **Action**: 추론 결과(데미지)를 Redis Pub/Sub 채널로 발행 → Unity 클라이언트가 구독하여 보스 타격

---

## 🔧 Technology Stack

| Category | Tech Stack |
| --- | --- |
| **Frontend** |  |
| **Backend** |  |
| **AI / ML** |  |
| **Game** |  |
| **Infrastructure** |  |
| **Database** |  |

---

## 🚀 Technical Challenges & Solutions (트러블슈팅)

### 1. 실시간 영상 처리 지연 (Latency) 해결

* **문제**: HTTP 요청으로 프레임을 전송 시 오버헤드로 인해 FPS가 15 이하로 떨어지는 현상 발생
* **해결**:
* **WebSocket + Redis Pub/Sub 도입**: 지속적인 연결을 유지하며, 이미지 처리를 비동기 큐(Queue) 방식으로 전환.
* **이미지 압축 최적화**: JPEG 품질 조절 및 Base64 인코딩 최적화로 페이로드 크기 40% 감소.


* **결과**: 평균 지연 시간 **200ms → 50ms 미만** 단축, 안정적인 **60fps** 확보.

### 2. 웹(Web)과 유니티(Unity) 간의 통신 장벽

* **문제**: 브라우저 기반의 웹과 로컬 설치형 게임 간의 실시간 데이터 동기화 어려움.
* **해결**:
* **Redis를 브리지(Bridge)로 활용**: 웹과 유니티가 동일한 Redis 채널을 구독하게 하여 데이터 파이프라인 구축.
* **Deep Link 커스텀 프로토콜**: `fitboss://` 스키마를 정의하여 웹에서 토큰과 세션 정보를 게임으로 안전하게 전달.



### 3. AI 모델의 개인화와 배포 효율성

* **문제**: 사용자마다 체형이 달라 범용 모델의 정확도가 떨어짐.
* **해결**:
* **Adapter Pattern 적용**: 거대한 Base 모델을 재학습하는 대신, 경량화된 Adapter 레이어만 사용자별로 학습(`train_adapter.py`).
* **Hot-Reloading Architecture**: 학습된 `.pth` 파일이 생성되면, 서버 재배포 없이 메모리 상에서 모델 인스턴스만 교체하는 로직 구현.



---

## 📂 Project Structure

```bash
FIT-BOSS/
├── 📂 ai_models           # AI Core (Transformer, LSTM, Runner)
│   ├── 📂 projects        # 운동 종목별 학습 모델 (.pth)
│   └── 📂 realtime        # 실시간 추론 파이프라인 코드
├── 📂 backend             # FastAPI Server
│   ├── 📂 routers         # REST API & WebSocket Endpoints
│   ├── 📂 services        # 비즈니스 로직
│   └── 📂 adapters        # 사용자별 개인화 모델 저장소
├── 📂 frontend            # Vue.js Client
│   ├── 📂 src/views       # UI Pages (Game, Modes, MyPage)
│   └── 📂 src/components  # Reusable Components
├── 📂 fitboss2026         # Unity Game Project
└── 📄 docker-compose.yml  # Container Orchestration

```

---

## 💿 Installation & Run

### Prerequisites

* Docker & Docker Compose
* Node.js 18+ (Frontend Local)
* Python 3.11+ (Backend Local)

### Quick Start (with Docker)

```bash
# 1. Clone the repository
git clone [https://github.com/SSAFY-14th/FIT-BOSS.git](https://github.com/SSAFY-14th/FIT-BOSS.git)
cd FIT-BOSS

# 2. Setup Environment Variables
cp backend/.env.example backend/.env
cp frontend/.env.example frontend/.env

# 3. Build & Run
docker-compose up -d --build

```

---

## 👨‍💻 Contributors (Team E102)

| Role | Name | Position & Stack |
| --- | --- | --- |
| **Leader** | **김SSAFY** | **Unity / PM**<br>

<br>- 보스 레이드 시스템 구현, 타격감 최적화 |
| **Member** | **이Backend** | **Infra / AI Serving**<br>

<br>- CI/CD 파이프라인, Redis 아키텍처, AI 모델 최적화 |
| **Member** | **박Backend** | **Core Backend**<br>

<br>- API 설계, DB 모델링, WebSocket 통신 구현 |
| **Member** | **최Frontend** | **Frontend Leader**<br>

<br>- UI/UX 디자인, 대시보드 시각화, 반응형 웹 |
| **Member** | **정AI** | **AI Engineering**<br>

<br>- MediaPipe 튜닝, 어댑터 모델 학습 파이프라인 구축 |

---

<div align="center">

Copyright © 2026 FIT-BOSS Team. All Rights Reserved.

</div>

```

```