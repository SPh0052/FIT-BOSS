# routers/sensor_router.py

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from utils.connection_manager import manager
import services.sensor_service as sensor_service
import json

router = APIRouter(prefix="/ws", tags=["Sensor"])

@router.websocket("/sensor")
async def websocket_sensor_endpoint(websocket: WebSocket):
    # 1. 연결 수락
    await manager.connect(websocket)
    print(f"[WS DEBUG] Client Connected: {websocket.client}") # 접속자 IP 확인
    
    try:
        while True:
            # [수정 1] receive_json() 대신 receive_text() 사용
            # 이유: JSON 형식이 깨져서 오면 receive_json은 에러를 뱉지만, receive_text는 일단 받아서 보여줍니다.
            raw_data = await websocket.receive_text()
            
            # [수정 2] 들어온 원시 데이터 로그 찍기 (여기가 핵심)
            print(f"[WS RECEIVE] Raw Data: {raw_data}") 

            # 2. 수동 파싱 (여기서 에러나면 ESP32가 보내는 문자열 포맷 문제임)
            try:
                data = json.loads(raw_data)
            except json.JSONDecodeError:
                print(f"[WS ERROR] JSON 파싱 실패! 받은 데이터: {raw_data}")
                continue # 다음 루프로 넘어감

            # 3. 서비스 로직 (일단 주석 처리 추천)
            # 데이터가 잘 들어오는 게 확인될 때까지 서비스 로직은 잠시 꺼두세요.
            # response = await sensor_service.process_sensor_data(data)
            
            # 4. 에코 (테스트용)
            # await websocket.send_json({"echo": data})
            
    except WebSocketDisconnect:
        print("[WS DEBUG] Client Disconnected")
        manager.disconnect(websocket)
        
    except Exception as e:
        print(f"[WS CRITICAL ERROR] {e}")
        manager.disconnect(websocket)