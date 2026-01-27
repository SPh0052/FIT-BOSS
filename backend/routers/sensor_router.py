# routers/sensor_router.py

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends
from utils.connection_manager import manager
import services.sensor_service as sensor_service
import json

router = APIRouter(prefix="/ws", tags=["Sensor"])

@router.websocket("/sensor")
async def websocket_sensor_endpoint(websocket: WebSocket):
    """
    [웹소켓] 센서 데이터 실시간 수신 엔드포인트
    ESP32 -> (PC/Mobile) -> WebSocket -> Here
    """
    # 1. 연결 수락
    await manager.connect(websocket)
    
    try:
        while True:
            # 2. 데이터 수신 (JSON 형태 기대)
            # ESP32 Code: "{\"ts\":1234, \"emg\":500}"
            data = await websocket.receive_json()
            
            # 3. 서비스 로직 호출 (파싱 및 처리)
            response = await sensor_service.process_sensor_data(data)
            
            # 4. 처리 결과 클라이언트로 다시 전송 (게임 엔진 등에서 반응하기 위함)
            # 필요 없다면 생략 가능하지만, 확인용으로 echo 해주는 것이 좋음
            await websocket.send_json(response.model_dump())
            
    except WebSocketDisconnect:
        # 연결 끊김 처리
        manager.disconnect(websocket)
        
    except json.JSONDecodeError:
        # JSON이 아닌 이상한 데이터가 들어왔을 때
        print("[WS Error] Invalid JSON received")
        await websocket.send_json({"status": "error", "message": "Invalid JSON format"})
        
    except Exception as e:
        print(f"[WS Error] Unexpected error: {e}")
        manager.disconnect(websocket)