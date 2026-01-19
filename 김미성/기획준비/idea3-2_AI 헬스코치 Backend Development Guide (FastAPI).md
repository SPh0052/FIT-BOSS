# 🛠️ AI 헬스코치 Backend Development Guide (FastAPI)

## 1. 개요 (Overview)

본 문서는 **FastAPI**를 활용하여 IoT 센서(IMU, EMG) 데이터를 실시간으로 수신하고, 데이터 퓨전 알고리즘을 거쳐 Vue/Unity 클라이언트로 전송하는 백엔드 서버 구축 가이드입니다.

### 🎯 핵심 역할

1. **WebSocket 통신:** 하드웨어(센서)와 프론트엔드(게임) 간의 양방향 실시간 통신 보장.
2. **센서 퓨전 (Sensor Fusion):** IMU(2-Point) 각도 계산 및 EMG 트리거 판별 로직 수행.
3. **햅틱 피드백 제어:** 게임 상황에 따른 진동 명령을 하드웨어로 역전송.

---

## 2. 시스템 아키텍처 (Architecture)

```mermaid
graph LR
    A[Arduino/Sensor] -- Serial --> B[Python Bridge (Edge)]
    B -- WebSocket --> C((FastAPI Server))
    C -- WebSocket --> D[Vue.js + Unity WebGL]
    
    subgraph FastAPI Logic
    C --> E[Data Processing]
    E --> F[DB (Log)]
    end
```

---

## 3. 프로젝트 구조 (Directory Structure)

```bash
backend/
├── app/
│   ├── __init__.py
│   ├── main.py              # 앱 진입점 (Socket 엔드포인트)
│   ├── connection.py        # WebSocket 연결 관리자
│   ├── models.py            # 데이터 스키마 (Pydantic)
│   └── services/
│       ├── __init__.py
│       └── fusion_logic.py  # 핵심: 센서 퓨전 알고리즘
├── requirements.txt
└── .env
```

---

## 4. 환경 설정 (Setup)

### 필수 라이브러리 설치

```bash
pip install fastapi uvicorn[standard] websockets pydantic numpy
```

---

## 5. 핵심 코드 구현 (Implementation)

### 5.1. 데이터 모델 정의 (`app/models.py`)

하드웨어에서 올라오는 데이터와 클라이언트로 보낼 데이터 형식을 정의합니다.

```python
from pydantic import BaseModel
from typing import Optional

# 1. 하드웨어 -> 서버 (수신 데이터)
class SensorData(BaseModel):
    imu_thorax: float  # 흉추 각도 (IMU 1)
    imu_pelvis: float  # 골반 각도 (IMU 2)
    emg_value: int     # 근전도 값 (0~1023)
    
# 2. 서버 -> 클라이언트/하드웨어 (송신 데이터)
class GameStatus(BaseModel):
    lumbar_angle: float     # 계산된 허리 각도
    is_muscle_active: bool  # 근육 활성 여부 (Trigger)
    posture_state: str      # 'GOOD', 'BAD_SPINE', 'BAD_MUSCLE'
    haptic_command: Optional[str] = None # 'VIB_SHORT', 'VIB_LONG'
```

---

### 5.2. 센서 퓨전 로직 (`app/services/fusion_logic.py`)

**[2차 디벨롭 핵심]** 2개의 IMU 차이값을 계산하고 EMG 임계값을 판단하는 로직입니다.

```python
class FusionEngine:
    def __init__(self):
        # 임계값 설정 (튜닝 필요)
        self.EMG_THRESHOLD = 300 
        self.NEUTRAL_MIN = 10  # 척추 중립 최소 각도
        self.NEUTRAL_MAX = 30  # 척추 중립 최대 각도

    def process(self, thorax: float, pelvis: float, emg: int) -> dict:
        # 1. 2-Point 각도 계산 (요추 각도 = 흉추 - 골반)
        lumbar_angle = abs(thorax - pelvis)

        # 2. EMG 트리거 판별
        is_active = emg > self.EMG_THRESHOLD

        # 3. 상태 및 햅틱 패턴 결정
        status = "BAD"
        haptic = None

        if self.NEUTRAL_MIN <= lumbar_angle <= self.NEUTRAL_MAX:
            if is_active:
                status = "GOOD"
                haptic = "VIB_SHORT" # 칭찬 진동 (징-)
            else:
                status = "BAD_MUSCLE" # 자세는 좋은데 힘이 없음
        else:
            status = "BAD_SPINE" # 허리가 말림
            haptic = "VIB_LONG"  # 경고 진동 (지이이잉-)

        return {
            "lumbar_angle": round(lumbar_angle, 2),
            "is_muscle_active": is_active,
            "posture_state": status,
            "haptic_command": haptic
        }

fusion_engine = FusionEngine()
```

---

### 5.3. WebSocket 매니저 (`app/connection.py`)

하드웨어와 웹 클라이언트를 구분하여 관리합니다.

```python
from fastapi import WebSocket
from typing import List, Dict

class ConnectionManager:
    def __init__(self):
        # 연결된 클라이언트 관리 (하드웨어 / 웹 구분)
        self.active_connections: List[WebSocket] = []
        self.hardware_socket: WebSocket | None = None

    async def connect(self, websocket: WebSocket, client_type: str):
        await websocket.accept()
        if client_type == "hardware":
            self.hardware_socket = websocket
            print("🔌 Hardware Connected")
        else:
            self.active_connections.append(websocket)
            print(f"💻 Web Client Connected: {len(self.active_connections)} total")

    def disconnect(self, websocket: WebSocket, client_type: str):
        if client_type == "hardware":
            self.hardware_socket = None
        elif websocket in self.active_connections:
            self.active_connections.remove(websocket)

    # 웹 클라이언트들에게 데이터 방송 (게임 UI 업데이트용)
    async def broadcast_to_web(self, message: dict):
        for connection in self.active_connections:
            await connection.send_json(message)
            
    # 하드웨어에게 명령 전송 (햅틱 피드백용)
    async def send_to_hardware(self, message: str):
        if self.hardware_socket:
            await self.hardware_socket.send_text(message)

manager = ConnectionManager()
```

---

### 5.4. 메인 애플리케이션 (`app/main.py`)

엔드포인트를 구성하고 전체 흐름을 제어합니다.

```python
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from app.connection import manager
from app.models import SensorData
from app.services.fusion_logic import fusion_engine
import json

app = FastAPI(title="AI Health Coach Fusion Server")

@app.websocket("/ws/{client_type}")
async def websocket_endpoint(websocket: WebSocket, client_type: str):
    """
    client_type: 'hardware' (Arduino/Jetson) 또는 'web' (Vue/Unity)
    """
    await manager.connect(websocket, client_type)
    
    try:
        while True:
            # 1. 데이터 수신
            data = await websocket.receive_text()
            
            # 하드웨어에서 온 데이터만 처리 (웹은 수신만 함)
            if client_type == "hardware":
                try:
                    sensor_json = json.loads(data)
                    
                    # 2. 로직 처리 (Fusion Engine)
                    result = fusion_engine.process(
                        sensor_json['thorax'], 
                        sensor_json['pelvis'], 
                        sensor_json['emg']
                    )
                    
                    # 3. 웹 클라이언트로 방송 (게임 화면 갱신)
                    await manager.broadcast_to_web(result)

                    # 4. 햅틱 피드백이 필요하면 하드웨어로 역전송
                    if result['haptic_command']:
                        await manager.send_to_hardware(result['haptic_command'])
                        
                except Exception as e:
                    print(f"Error processing data: {e}")

    except WebSocketDisconnect:
        manager.disconnect(websocket, client_type)
        print(f"{client_type} disconnected")
```

---

## 6. 실행 및 테스트 (Run & Test)

### 서버 실행

```bash
uvicorn app.main:app --reload --host 0.0.0.0 --port 8000
```

### 데이터 송신 예시 (Hardware Side Simulation)

* **URL:** `ws://localhost:8000/ws/hardware`
* **Payload:**

```json
{
    "thorax": 90.5,
    "pelvis": 80.2,
    "emg": 450
}
```

### Vue.js 연결 예시 (Frontend Side)

```javascript
const socket = new WebSocket("ws://localhost:8000/ws/web");

socket.onmessage = (event) => {
    const data = JSON.parse(event.data);
    console.log("Status:", data.posture_state);
    
    // Unity로 데이터 전달
    gameInstance.SendMessage('Player', 'UpdateStatus', data.posture_state);
};
```

---

## 7. 주요 고려 사항 (Tips)

* **Latency (지연 시간):** 로컬 네트워크(WiFi)에서는 50ms 이내의 반응 속도를 보장해야 합니다. `process` 로직이 너무 무거워지지 않도록 주의하세요.
* **예외 처리:** 하드웨어 연결이 끊겼을 때 서버가 죽지 않도록 `try-except` 블록을 꼼꼼히 관리해야 합니다.
* **보안:** 실제 배포 시에는 `CORSMiddleware` 설정이 필요할 수 있습니다.

