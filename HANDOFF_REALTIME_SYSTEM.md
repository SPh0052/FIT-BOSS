# Fit-Boss 실시간 운동 연동 시스템 - 인수인계 기술 문서

> **작성일**: 2026-02-08
> **대상**: 백엔드 개발자 인수인계용
> **범위**: AI 엔진 ~ Redis ~ Backend ~ WebSocket ~ Unity 전체 파이프라인

---

## 1. System Architecture (전체 구성도)

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        사용자 PC (로컬) / 서버                          │
│                                                                         │
│  ┌──────────────┐         ┌───────────┐        ┌────────────────────┐  │
│  │  AI Runner   │──SET──→ │           │ ←poll─ │  FastAPI Backend   │  │
│  │  (Python)    │──RPUSH→ │   Redis   │        │  (realtime_router) │  │
│  │              │──PUB──→ │  6379     │ ←SUB── │                    │  │
│  └──────┬───────┘         └─────┬─────┘        └────────┬───────────┘  │
│         │                       │                       │ WebSocket    │
│    cv2.VideoCapture         PUB/SUB 직접          /ws/exercise/{uid}   │
│    (카메라 점유)            구독 (Unity)                │              │
│                                 │                       │              │
│                          ┌──────▼──────┐         ┌──────▼──────┐      │
│                          │   Unity     │         │  Frontend   │      │
│                          │   Game      │         │  (Vue.js)   │      │
│                          │  (.exe)     │         │             │      │
│                          └─────────────┘         └─────────────┘      │
└─────────────────────────────────────────────────────────────────────────┘
```

### 핵심 통신 경로 3가지

| 경로 | 방식 | 용도 |
|------|------|------|
| **AI → Frontend** | Redis SET/RPUSH → Backend poll → WebSocket | 영상 프레임 + 운동 데이터 (EMG, 정확도, Rep/Set) |
| **AI → Unity** | Redis PUBLISH (Pub/Sub 직접 구독) | Rep 완료 시 데미지 전송 → 보스 공격 트리거 |
| **Frontend → Unity** | Deep Link (`fitboss://`) | 게임 실행 + Redis 접속 정보 전달 |

---

## 2. Data Flow Diagram (상세 데이터 흐름)

### 2.1 전체 세션 생명주기

```
[Frontend LobbyView]
    │
    ├─ 1. POST /api/v1/game/start           → GameLog 생성, log_id 반환
    ├─ 2. POST /api/v1/realtime/session/start → Redis 세션 키 생성, session_id 반환
    ├─ 3. POST /api/v1/realtime/ai/start     → AI Runner 서브프로세스 실행
    ├─ 4. WebSocket /ws/exercise/{user_id}    → 실시간 데이터 스트리밍 시작
    ├─ 5. Deep Link: fitboss://start?token=...&userId=...&redisAddr=...&channel=...
    │     → Unity .exe 실행
    │
    │  ... 운동 진행 중 ...
    │
    ├─ 6. POST /api/v1/realtime/session/end  → HealthLog 저장, 평균값 반환
    ├─ 7. POST /api/v1/realtime/ai/stop      → AI Runner 프로세스 종료
    └─ 8. Router → /result 페이지로 이동
```

### 2.2 프레임 단위 데이터 흐름 (AI → Frontend)

```
AI Runner (매 프레임)
    │
    ├─ [Track 1: 영상] Redis SET exercise:frame:{user_id}
    │     └─ 값: JSON { "frame": "<base64_jpeg>", "timestamp": "..." }
    │     └─ TTL: 5초 (실시간 버퍼, 최신 1개만)
    │
    └─ [Track 2: 데이터] Redis RPUSH exercise:data:{user_id}:{session_id}
          └─ 매 3프레임마다 (DATA_PUSH_INTERVAL = 3)
          └─ 값: JSON ↓
```

**Track 2 데이터 JSON 구조:**
```json
{
    "left_emg": 45,          // 왼쪽 근활성도 (0-100, 정수)
    "right_emg": 42,         // 오른쪽 근활성도 (0-100, 정수)
    "accuracy": 85,          // 자세 정확도 (0-100, 정수)
    "rep_count": 2,          // 현재 Rep 수 (0-based → 수행 중인 Rep N의 값은 N-1)
    "set_count": 1,          // 현재 Set 번호 (1-based)
    "phase": "DOWN",         // 운동 단계: READY | DOWN | BOTTOM | UP
    "errors": {              // LSTM 오류 검출 결과 (있을 때만)
        "knee_valgus": 0.72,
        "depth_shallow": 0.31
    },
    "error_detected": true,
    "timestamp": "2026-02-08T14:30:15.123456"
}
```

**Backend (realtime_router.py) 폴링 → WebSocket 전송:**
```
frame_poller (30fps):  Redis GET exercise:frame:{uid} → WebSocket { type: "FRAME", frame, timestamp }
data_poller  (10Hz):   Redis LRANGE exercise:data:{uid}:{sid} → WebSocket { type: "REALTIME_DATA", ... }
```

### 2.3 Rep 완료 → Unity 공격 트리거 (핵심 경로)

```
AI Runner on_rep_complete()
    │
    ├─ 1. Rep 피크값 수집: max_emg, max_accuracy, rep_damage
    │     └─ rep_damage = BASE_DAMAGE(40) × (max_emg/100) × (max_accuracy/100)
    │
    ├─ 2. Redis PUBLISH exercise:session:{user_id}
    │     └─ 별도 데몬 스레드에서 실행 (메인 루프 블로킹 방지)
    │
    └─ JSON 메시지 ↓

{
    "type": "REP_COMPLETE",
    "user_id": 3,
    "session_id": "42",
    "rep_count": 2,
    "set_count": 1,
    "rep_damage": 28,        // ★ Unity가 읽는 핵심 필드
    "max_emg": 85,
    "max_accuracy": 82,
    "timestamp": "2026-02-08T14:30:20.456789"
}
```

**Unity 수신측 (RedisDamageReceiver.cs):**
```csharp
// StackExchange.Redis로 직접 구독
sub.Subscribe(RedisChannel.Literal(channelName), (channel, message) => {
    var baseMsg = JsonUtility.FromJson<BaseMessage>(msgStr);

    if (baseMsg.type == "REP_COMPLETE") {
        var repData = JsonUtility.FromJson<RepCompleteData>(msgStr);
        int damage = repData.rep_damage;  // ★ rep_damage 필드에서 데미지 추출
    }
    else if (baseMsg.type == "SET_COMPLETE") {
        damage = 0;  // 세트 완료 시 중복 공격 방지
    }

    // 메인 스레드에서 공격 실행
    UnityMainThreadDispatcher.Instance().Enqueue(() => {
        magicTester.ProcessAIDamage(damage);
    });
});
```

### 2.4 세트 완료 시

```
AI Runner on_set_complete() (3회 Rep 완료 후)
    │
    └─ Redis PUBLISH exercise:session:{user_id}

{
    "type": "SET_COMPLETE",
    "user_id": 3,
    "session_id": "42",
    "set_count": 1,
    "total_damage": 95,       // 세트 내 모든 Rep 데미지 합계
    "timestamp": "..."
}
```

> **중요**: Unity는 `SET_COMPLETE` 수신 시 `damage = 0`으로 처리 (이미 각 Rep마다 공격했으므로 중복 방지)

---

## 3. Key Components (핵심 파일 상세)

### 3.1 AI Runner (`ai_models/realtime/realtime_exercise_runner.py`)

| 항목 | 설명 |
|------|------|
| **실행 방법** | `python realtime_exercise_runner.py --exercise squat --user_id 3 --session_id 42` |
| **카메라** | `cv2.VideoCapture(camera_index)` — 프론트엔드와 **카메라 경합** 주의 |
| **AI 모델** | MediaPipe Pose → EMG Predictor (Transformer, 30-frame) + Error Classifier (LSTM, 16-frame) |
| **Redis 라이브러리** | `redis.Redis` (동기) — ConnectionPool, max_connections=10, retry_on_timeout=True |
| **데이터 전송** | `send_to_frontend()` — 데몬 스레드 (메인 루프 ≠ 전송 루프) |
| **Unity 전송** | `publish_rep_to_unity()` / `publish_to_unity()` — 별도 데몬 스레드 |

**핵심 설정 파일: `ai_models/realtime/config.py`**
```python
REDIS_HOST = "localhost"           # ★ 배포 시 환경변수화 필요
REDIS_PORT = 6379
REDIS_CHANNEL_PREFIX = "exercise:session"   # Unity Pub/Sub 채널
BACKEND_URL = "http://localhost:8000"
BASE_DAMAGE = 40                   # 데미지 기본값 (보스 HP 100 기준)
REPS_PER_SET = 3                   # 1세트 = 3회
```

**Rep 카운팅 로직 (EMG 기반):**
```python
# EMG_THRESHOLD_MAP: 모든 운동 (50, 30)
# avg_emg > 50 → rep 시작
# avg_emg < 30 → rep 완료
# REP_COOLDOWN_SEC = 0.5초 (노이즈 방지)
```

### 3.2 Backend (`backend/routers/realtime_router.py`)

**WebSocket 엔드포인트: `/ws/exercise/{user_id}`**

4개 비동기 Task가 동시 실행:

| Task | 역할 | 주기 |
|------|------|------|
| `frame_poller` | Redis GET + DEL → WebSocket `FRAME` 전송 | 33ms (~30fps) |
| `data_poller` | Redis LRANGE → WebSocket `REALTIME_DATA` 전송 | 100ms (10Hz) |
| `pubsub_listener` | Redis Pub/Sub 구독 → 중계 (SET_COMPLETE 등) | 이벤트 기반 |
| `receiver` | 프론트에서 보낸 이미지를 Redis에 저장 | 이벤트 기반 |

**REST 엔드포인트:**

| Endpoint | Method | 용도 |
|----------|--------|------|
| `/realtime/session/start` | POST | 세션 시작 (Redis 키 생성) |
| `/realtime/session/end` | POST | 세션 종료 (HealthLog 저장, 칼로리 계산) |
| `/realtime/ai/start` | POST | AI Runner 서브프로세스 실행 |
| `/realtime/ai/stop` | POST | AI Runner 프로세스 종료 |
| `/realtime/set-complete` | POST | 세트 완료 데미지 Redis Publish (호환용) |

### 3.3 Unity C# Scripts (`ai_models/unity_code/`)

| 파일 | 역할 |
|------|------|
| `FitBossNetworkManager.cs` | 딥링크 파싱, Redis/채널 정보 추출, 게임 API 호출 |
| `RedisDamageReceiver.cs` | Redis Pub/Sub 구독, REP_COMPLETE/SET_COMPLETE 메시지 파싱 |
| `MagicTester.cs` | 공격 로직: `ProcessAIDamage(damage)` → 등급별 마법/필살기 연출 |
| `UnityMainThreadDispatcher.cs` | Redis 콜백(서브 스레드) → Unity 메인 스레드 디스패칭 |

**Unity 공격 등급 기준:**
```
damage >= 80  → High  : 강한 마법 (큰 이펙트, 2초)
damage >= 50  → Medium : 중간 마법 (보통 이펙트, 1.5초)
damage <  50  → Low   : 약한 마법 (작은 이펙트, 1초)
보스 체력 ≤ damage → 필살기 (근접 돌진 + 폭발 연출)
```

### 3.4 Frontend (`frontend/src/views/modes/GeneralModeView.vue`)

- WebSocket `/ws/exercise/{user_id}` 연결
- `FRAME` 메시지 → Canvas에 AI 처리된 영상 표시
- `REALTIME_DATA` 메시지 → EMG 게이지, 정확도, Rep/Set 카운터 업데이트
- AI 모드에서는 `startWebcam()` 호출 안 함 (카메라 경합 방지)

---

## 4. Redis Key 구조

```
exercise:frame:{user_id}                    # 영상 프레임 (SET, TTL 5초)
exercise:data:{user_id}:{session_id}        # 운동 데이터 (LIST, TTL 2시간)
exercise:active_session:{user_id}           # 활성 세션 정보 (HASH)
exercise:session:{user_id}                  # Pub/Sub 채널 (Unity 구독)
```

| 키 | 타입 | 쓰기 주체 | 읽기 주체 |
|----|------|-----------|-----------|
| `exercise:frame:{uid}` | STRING | AI Runner (SET) | Backend frame_poller (GET+DEL) |
| `exercise:data:{uid}:{sid}` | LIST | AI Runner (RPUSH) | Backend data_poller (LRANGE) |
| `exercise:active_session:{uid}` | HASH | Backend (HSET) | Backend data_poller |
| `exercise:session:{uid}` | CHANNEL | AI Runner (PUBLISH) | **Unity 직접 구독** |

---

## 5. Development Workflow (협업 프로세스)

### 5.1 현재 Unity 협업 방식

```
[AI/Backend 개발자]                    [Unity 개발자]
       │                                    │
  1. .cs 파일 수정                           │
  (RedisDamageReceiver.cs 등)               │
       │                                    │
  2. 수정된 .cs 파일 전달 ──────────────→   │
       │                               3. Unity 프로젝트에 반영
       │                               4. 빌드 (.exe 생성)
       │   ←──────────────────────── 5. .exe 파일 전달
       │
  6. .exe 실행하여 통합 테스트
```

### 5.2 로컬 개발 환경 구축 (빠른 시작)

**1단계: Redis 서버 시작**
```bash
redis-server
# 또는 Docker: docker run -d -p 6379:6379 redis:latest
```

**2단계: Backend 시작**
```bash
cd backend
pip install -r requirements.txt
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

**3단계: Frontend 시작**
```bash
cd frontend
npm install
npm run dev
```

**4단계: AI Runner 테스트 (단독 실행)**
```bash
cd ai_models/realtime
python realtime_exercise_runner.py --exercise dumbbell_curl --user_id 3 --session_id test_001
```

**5단계: Unity 테스트**
- `.exe` 직접 실행 (isLocalTest = true 모드)
- 또는 딥링크: `fitboss://start?token=test&userId=3&redisAddr=127.0.0.1:6379&channel=exercise:session:3`

### 5.3 Redis CLI로 실시간 모니터링

```bash
# AI → Frontend 영상 확인
redis-cli GET exercise:frame:3

# AI → Frontend 데이터 확인
redis-cli LLEN exercise:data:3:test_001
redis-cli LRANGE exercise:data:3:test_001 -1 -1

# AI → Unity Pub/Sub 모니터링
redis-cli SUBSCRIBE exercise:session:3

# 활성 세션 확인
redis-cli HGETALL exercise:active_session:3
```

---

## 6. 딥링크 & Unity Redis 연결 구조

### 6.1 현재 딥링크 (LobbyView.vue)

```javascript
// 현재 코드 (redisAddr, channel 누락!)
const deepLink = `fitboss://start?token=${token}&userId=${myUserId.value}`;
```

### 6.2 수정 필요 사항 (프론트엔드)

```javascript
// 수정 후: Redis 정보 포함
const redisAddr = '127.0.0.1:6379';  // 배포 시: 서버 Redis 주소
const channel = `exercise:session:${myUserId.value}`;
const deepLink = `fitboss://start?token=${token}&userId=${myUserId.value}&redisAddr=${encodeURIComponent(redisAddr)}&channel=${encodeURIComponent(channel)}`;
```

### 6.3 Unity 연결 흐름

```
딥링크 URL 파싱 (FitBossNetworkManager.ParseCommandLineArgs)
    │
    ├─ redisAddr 있음? → InitializeAndConnect(webRedisAddr, webChannel)  [배포 모드]
    ├─ isLocalTest?    → InitializeAndConnect("127.0.0.1:6379", "exercise:session:1")  [로컬 모드]
    └─ 둘 다 아님?    → Redis 연결 안 됨 (★ 현재 문제점)
```

---

## 7. 로컬 vs 배포 환경 차이점

| 구분 | 로컬 | 배포 |
|------|------|------|
| Redis 위치 | `localhost:6379` | 서버 내부 (`redis:6379` 또는 Docker network) |
| AI Runner Redis | `config.py` → `REDIS_HOST = "localhost"` | 같은 서버에서 실행 → `localhost` 유지 가능 |
| Backend Redis | `backend/config.py` → `REDIS_HOST = "localhost"` | Docker compose에서 `redis` 서비스명 |
| Unity Redis | 딥링크 `redisAddr` 파라미터 | **공인 IP 필요** (보안 이슈 있음) |
| Backend API | `http://localhost:8000` | `https://i14e102.p.ssafy.io` |
| Unity API | `FitBossNetworkManager.isLocalTest` 토글 | `false` → `https://i14e102.p.ssafy.io/api/v1/game` |

### 배포 시 핵심 이슈: Unity → Redis 직접 접속

```
[사용자 PC]                              [배포 서버]
 Unity.exe ──── Redis 직접 구독 ────→    Redis:6379
                (공인IP 필요!)
```

**문제점:**
- Redis 기본 설정은 `bind 127.0.0.1` (외부 접속 차단)
- 6379 포트 방화벽 개방 필요
- Redis에 비밀번호 없으면 보안 취약

**해결 방안 (우선순위):**
1. **Redis 외부 개방** (단기): `bind 0.0.0.0`, `requirepass` 설정, 방화벽 6379 허용
2. **WebSocket 프록시** (장기 권장): Backend가 Redis Pub/Sub → WebSocket으로 중계, Unity는 WebSocket 클라이언트로 수신

---

## 8. Known Issues & To-Do

### 8.1 알려진 이슈

| 이슈 | 상태 | 설명 |
|------|------|------|
| Redis Timeout (간헐적) | 모니터링 중 | AI Runner의 ConnectionPool `retry_on_timeout=True`로 대응. 고부하 시 발생 가능 |
| 고아 AI 프로세스 | 해결됨 | Backend 재시작 시 이전 AI 프로세스 잔존 → `_kill_orphan_processes()`로 정리 |
| data_poller 세션 캐시 미갱신 | 해결됨 | 50회 empty poll 후 세션 재탐색 로직 추가 |
| 딥링크에 Redis 정보 미포함 | **미해결** | LobbyView.vue에 `redisAddr`, `channel` 파라미터 추가 필요 |
| Unity 로컬 폴백 미동작 | **미해결** | `RedisDamageReceiver.Start()` 비어있음 — 딥링크 파라미터 없으면 연결 안 됨 |
| 배포 시 Unity→Redis 직접 접속 | **미해결** | Redis 외부 개방 또는 WebSocket 프록시 필요 |

### 8.2 Unity 애니메이션 트리거 검증 상태

| 항목 | 상태 |
|------|------|
| `REP_COMPLETE` → `ProcessAIDamage(rep_damage)` | 로직 완성, 로컬 테스트 통과 |
| `rep_damage` 필드 파싱 (기존 `int.TryParse` → JSON 파싱) | 수정 완료 |
| 데미지 등급별 마법 연출 (Low/Medium/High) | Unity 측 구현 완료 |
| 필살기 연출 (보스 체력 ≤ damage) | Unity 측 구현 완료 |
| 3회 반복 후 카운터 리셋 (currentReps → 0) | 구현 완료 |
| **실제 빌드 통합 테스트** | **최종 검증 필요** |

---

## 9. 메시지 타입 요약 (Quick Reference)

### AI Runner → Redis → Unity (Pub/Sub)

| type | 트리거 | 핵심 필드 | Unity 동작 |
|------|--------|-----------|------------|
| `REP_COMPLETE` | 매 운동 1회 완료 | `rep_damage` (int) | `ProcessAIDamage(damage)` → 마법 공격 |
| `SET_COMPLETE` | 매 세트(3회) 완료 | `total_damage` (int) | damage=0 처리 (중복 방지) |

### Backend → WebSocket → Frontend

| type | 소스 | 핵심 필드 |
|------|------|-----------|
| `FRAME` | frame_poller | `frame` (base64 JPEG) |
| `REALTIME_DATA` | data_poller | `left_emg`, `right_emg`, `accuracy`, `rep_count`, `set_count`, `phase`, `errors` |

---

## 10. API 호출 순서 주의사항

### 세션 종료 시 반드시 지켜야 할 순서:

```
1. POST /realtime/session/end   ← 먼저! (Redis 데이터 수집 + DB 저장)
2. POST /realtime/ai/stop       ← 나중! (AI Runner 종료 시 Redis 키 삭제됨)
```

> **이유**: AI Runner의 `cleanup_redis_data()`가 종료 시 Redis 키를 삭제합니다.
> `ai/stop`을 먼저 호출하면 `session/end`에서 데이터를 읽을 수 없습니다.

### Unity 게임 종료 시:

```
Unity CallGameEnd() → POST /api/v1/game/end (게임 결과 저장)
```

---

## 11. 파일 트리 (관련 파일만)

```
S14P11E102/
├── ai_models/
│   ├── realtime/
│   │   ├── config.py                      # Redis/API/운동별 설정
│   │   ├── realtime_exercise_runner.py    # ★ AI 메인 루프 + Redis 발신
│   │   ├── accuracy_scorer.py             # 자세 정확도 (규칙 기반)
│   │   ├── emg_predictor.py               # EMG 예측 (Transformer)
│   │   ├── error_classifier.py            # 오류 분류 (LSTM)
│   │   └── test_api_communication.py      # 통신 테스트
│   │
│   └── unity_code/                        # ★ Unity 담당자 전달용
│       ├── FitBossNetworkManager.cs       # 딥링크 파싱 + 게임 API
│       ├── RedisDamageReceiver.cs         # Redis Pub/Sub 구독 + 데미지 파싱
│       ├── MagicTester.cs                 # 보스 공격 로직 + 연출
│       └── UnityMainThreadDispatcher.cs   # 스레드 디스패처
│
├── backend/
│   ├── config.py                          # REDIS_HOST, DB 설정
│   ├── routers/
│   │   └── realtime_router.py             # ★ WebSocket + REST API
│   ├── services/
│   │   └── realtime_service.py            # Redis 조작 서비스
│   └── utils/
│       └── connection_manager.py          # WebSocket 연결 관리
│
└── frontend/
    └── src/views/
        ├── modes/GeneralModeView.vue      # ★ 실시간 운동 화면
        ├── users/LobbyView.vue            # 딥링크 생성 (게임 시작)
        └── ResultView.vue                 # 결과 페이지
```

---

## 12. 트러블슈팅 가이드

### "Unity에서 공격이 안 나간다"

1. Redis 모니터링: `redis-cli SUBSCRIBE exercise:session:{user_id}`
2. AI Runner 로그에서 `[Redis] REP_COMPLETE →` 확인
3. Unity Console에서 `[Redis] 설정 로드 완료` 확인
4. 채널명 일치 확인: AI Runner `exercise:session:{user_id}` == Unity `channelName`

### "프론트엔드에 데이터가 안 보인다"

1. `redis-cli LLEN exercise:data:{user_id}:{session_id}` — 데이터 존재 확인
2. `redis-cli EXISTS exercise:frame:{user_id}` — 프레임 존재 확인
3. Backend 로그에서 `[DEBUG data_poller]` 확인
4. 고아 프로세스 확인: `powershell.exe -Command "Get-Process | Where-Object {$_.ProcessName -match 'python'}"` (Windows)

### "세션 종료 후 결과가 0으로 나온다"

1. API 호출 순서 확인: `session/end` → `ai/stop` (반드시 이 순서)
2. `session_id`가 `log_id`(정수)인지 UUID인지 확인 — GameLog 연결은 정수만 가능
3. ResultView에서 query param(`totalSets`, `duration` 등) 전달 확인
