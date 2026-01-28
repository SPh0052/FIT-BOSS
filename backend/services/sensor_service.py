# services/sensor_service.py

from schemas.sensor_schemas import SensorDataReq, SensorDataRes
from fastapi import HTTPException

# [설정] 근육 활성화로 판단할 임계값
EMG_THRESHOLD = 500 

async def process_sensor_data(data: dict) -> SensorDataRes:
    """
    센서 데이터를 파싱하고 유효성을 검사한 뒤 비즈니스 로직을 수행합니다.
    """
    try:
        # 1. [파싱 & 유효성 검사]
        sensor_data = SensorDataReq(**data)
        
        # 2. [비즈니스 로직] 데이터 가공
        raw_emg = sensor_data.emg
        
        # 3. [활성화 판단]
        is_muscle_active = raw_emg > EMG_THRESHOLD
        
        status_msg = "Muscle Activated!" if is_muscle_active else "Idle"

        print(f"[Sensor] TS: {sensor_data.ts} | EMG: {raw_emg} | State: {status_msg}")

        # 5. 결과 반환
        return SensorDataRes(
            status="success",
            message="Data processed",
            processed_emg=raw_emg,
            is_activated=is_muscle_active
        )

    except Exception as e:
        print(f"[Error] Sensor Data Parsing Failed: {e}")
        return SensorDataRes(
            status="error",
            message=str(e),
            processed_emg=0,
            is_activated=False
        )