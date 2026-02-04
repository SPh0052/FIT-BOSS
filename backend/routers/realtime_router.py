# routers/realtime_router.py
"""
실시간 운동 데이터 스트리밍 라우터

WebSocket 엔드포인트:
- /ws/exercise/{user_id} : Unity가 구독하여 실시간 보스 HP 업데이트

REST 엔드포인트:
- POST /api/v1/realtime/session/start : 세션 시작
- POST /api/v1/realtime/session/end : 세션 종료 및 요약 반환
- POST /api/v1/realtime/data : AI에서 실시간 데이터 전송
"""
import asyncio
import json
from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, HTTPException, status
from sqlalchemy.orm import Session
from pydantic import BaseModel
from typing import Optional
from datetime import datetime
import uuid

from db.database import get_db
from db.models import HealthLog, GameLog
from services.realtime_service import (
    realtime_service,
    RealtimeExerciseData,
)
from utils.connection_manager import manager

router = APIRouter(tags=["Realtime Exercise"])


# ========== Schemas ==========
class SessionStartReq(BaseModel):
    user_id: int
    sports_id: int
    log_id: int
    boss_id: Optional[int] = None
    log_id: Optional[int] = None  # 게임 시작 시 받은 GameLog ID


class SessionStartRes(BaseModel):
    success: bool
    session_id: str
    message: str


class SessionEndReq(BaseModel):
    user_id: int
    session_id: str


class SessionEndRes(BaseModel):
    success: bool
    message: str
    avg_emg: Optional[float] = None
    avg_accuracy: Optional[float] = None
    total_reps: Optional[int] = None
    total_damage: Optional[int] = None
    duration_seconds: Optional[int] = None
    health_log_id: Optional[int] = None


class RealtimeDataReq(BaseModel):
    """AI에서 전송하는 실시간 데이터"""
    user_id: int
    session_id: str
    sports_id: int

    left_emg: int = 0
    right_emg: int = 0
    accuracy: int = 100

    rep_count: int = 0
    set_count: int = 1
    is_valid_rep: bool = False


class RealtimeDataRes(BaseModel):
    success: bool
    message: str


class FrontendDataReq(BaseModel):
    """프론트엔드용 실시간 데이터 (매 프레임)"""
    user_id: int
    session_id: str
    sports_id: int
    left_emg: int = 0
    right_emg: int = 0
    accuracy: int = 100
    rep_count: int = 0
    set_count: int = 1
    timestamp: str = ""


class SetCompleteReq(BaseModel):
    """세트 완료 시 Unity로 전송할 데이터"""
    user_id: int
    session_id: str
    set_count: int
    total_damage: int  # 정수형 데미지


# ========== WebSocket Endpoints ==========
@router.websocket("/ws/exercise/{user_id}")
async def websocket_exercise_endpoint(websocket: WebSocket, user_id: int):
    """
    [WebSocket] 실시간 운동 데이터 스트리밍 (Unity용)
    """
    await websocket.accept()
    print(f"[WebSocket] Connected: user_id={user_id}")

    try:
        # Redis Pub/Sub 구독
        print(f"[WebSocket] Subscribing to Redis for user {user_id}...")
        async for data in realtime_service.subscribe_exercise_data(user_id):
            print(f"[WebSocket] Sending data to client: {data}")
            await websocket.send_json(data)

    except WebSocketDisconnect:
        print(f"[WebSocket] Disconnected: user_id={user_id}")
    except Exception as e:
        print(f"[WebSocket] Error: {e}")
        import traceback
        traceback.print_exc()
    finally:
        print(f"[WebSocket] Connection closed for user {user_id}")


# ========== REST Endpoints ==========
@router.post(
    "/api/v1/realtime/session/start",
    response_model=SessionStartRes,
    status_code=status.HTTP_201_CREATED
)
async def start_exercise_session(req: SessionStartReq):
    """
    운동 세션 시작

    - 게임 시작 시 호출 (Unity가 game/start 후 log_id를 받아서 호출)
    - session_id = log_id (문자열 변환), 없으면 UUID 생성
    """
    # log_id가 있으면 사용, 없으면 UUID 생성
    if req.log_id:
        session_id = str(req.log_id)
    else:
        session_id = str(uuid.uuid4())

    success = await realtime_service.start_session(
        user_id=req.user_id,
        session_id=session_id,
        sports_id=req.sports_id
    )

    if success:
        return SessionStartRes(
            success=True,
            session_id=session_id,
            message="세션이 시작되었습니다."
        )
    else:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="세션 시작 실패"
        )


@router.post("/api/v1/realtime/session/end", response_model=SessionEndRes)
async def end_exercise_session(req: SessionEndReq, db: Session = Depends(get_db)):
    """
    운동 세션 종료

    - 평균값 계산
    - health_logs 테이블에 저장
    - 게임 종료 시 호출
    """
    summary = await realtime_service.end_session(req.user_id, req.session_id)

    if not summary:
        return SessionEndRes(
            success=False,
            message="세션 데이터가 없습니다."
        )

    # health_logs에 저장
    try:
        health_log = HealthLog(
            user_id=summary.user_id,
            sports_id=summary.sports_id,
            set_count=summary.total_sets,
            count=summary.total_reps,
            plan_achieved=0.0,
            muscle_activity=int(summary.avg_emg),
            accuracy_score=int(summary.avg_accuracy)
        )
        db.add(health_log)
        db.flush() # ID 생성을 위해 flush
        
        # [추가] GameLog와 연결 (AI가 데이터를 저장하면 GameLog가 이를 참조)
        try:
            log_id = int(req.session_id)
            game_log = db.query(GameLog).filter(GameLog.log_id == log_id).first()
            if game_log:
                game_log.health_log_id = health_log.health_log_id
                print(f"[Session End] GameLog({log_id}) linked to HealthLog({health_log.health_log_id})")
        except ValueError:
            pass # session_id가 int가 아니면 무시 (테스트 등)

        db.commit()
        db.refresh(health_log)

        return SessionEndRes(
            success=True,
            message="세션이 종료되고 데이터가 저장되었습니다.",
            avg_emg=summary.avg_emg,
            avg_accuracy=summary.avg_accuracy,
            total_reps=summary.total_reps,
            total_damage=summary.total_damage,
            duration_seconds=summary.duration_seconds,
            health_log_id=health_log.health_log_id
        )

    except Exception as e:
        db.rollback()
        print(f"[Session End] DB 저장 실패: {e}")
        return SessionEndRes(
            success=False,
            message=f"DB 저장 실패: {str(e)}"
        )


@router.post("/api/v1/realtime/data", response_model=RealtimeDataRes)
async def receive_realtime_data(req: RealtimeDataReq):
    """
    [기존 호환용] AI에서 실시간 데이터 수신

    주의: 새로운 구조에서는 frontend-data와 set-complete를 사용합니다.
    """
    avg_emg = (req.left_emg + req.right_emg) // 2

    # 데미지 계산 (근활성도 + 정확도 기반)
    damage = calculate_damage(avg_emg, req.accuracy)

    data = RealtimeExerciseData(
        user_id=req.user_id,
        session_id=req.session_id,
        sports_id=req.sports_id,
        timestamp=datetime.now().isoformat(),
        left_emg=req.left_emg,
        right_emg=req.right_emg,
        avg_emg=avg_emg,
        accuracy=req.accuracy,
        rep_count=req.rep_count,
        set_count=req.set_count,
        damage=damage,
        is_valid_rep=req.is_valid_rep
    )

    success = await realtime_service.publish_exercise_data(data)

    if success:
        return RealtimeDataRes(success=True, message="OK")
    else:
        return RealtimeDataRes(success=False, message="Publish failed")


@router.post("/api/v1/realtime/frontend-data", response_model=RealtimeDataRes)
async def receive_frontend_data(req: FrontendDataReq):
    """
    [프론트엔드용] 매 프레임 실시간 데이터 수신

    - 매 프레임(또는 5프레임 단위)으로 AI에서 전송
    - 프론트엔드 막대그래프 업데이트용
    - Redis 발행 없음 (프론트엔드 직접 수신 또는 WebSocket 브로드캐스트)
    """
    avg_emg = (req.left_emg + req.right_emg) // 2

    # 세션 데이터 누적 (평균 계산용)
    await realtime_service.accumulate_frontend_data(
        user_id=req.user_id,
        session_id=req.session_id,
        emg=avg_emg,
        accuracy=req.accuracy,
        rep_count=req.rep_count
    )

    # WebSocket으로 프론트엔드에 브로드캐스트 (선택사항)
    await manager.broadcast_to_user(req.user_id, {
        "type": "REALTIME_DATA",
        "left_emg": req.left_emg,
        "right_emg": req.right_emg,
        "avg_emg": avg_emg,
        "accuracy": req.accuracy,
        "rep_count": req.rep_count,
        "set_count": req.set_count,
        "timestamp": req.timestamp or datetime.now().isoformat()
    })

    return RealtimeDataRes(success=True, message="OK")


@router.post("/api/v1/realtime/set-complete", response_model=RealtimeDataRes)
async def receive_set_complete(req: SetCompleteReq):
    """
    [Unity용] 세트 완료 시 데미지 전송

    - 1세트(3회) 완료 시점에만 호출
    - Total Damage를 Redis로 Unity에 전송
    - 데미지 공식: Σ(기본데미지 × Max근활성도 × Max정확도) 정수화
    """
    channel = f"exercise:session:{req.user_id}"

    message = {
        "type": "SET_COMPLETE",
        "user_id": req.user_id,
        "session_id": req.session_id,
        "set_count": req.set_count,
        "total_damage": req.total_damage,  # 정수!
        "timestamp": datetime.now().isoformat()
    }

    try:
        # Redis Publish (Unity가 Subscribe)
        await realtime_service.redis.publish(channel, json.dumps(message))
        print(f"[SetComplete] Published to {channel}: damage={req.total_damage}")
        return RealtimeDataRes(success=True, message=f"Damage {req.total_damage} sent to Unity")
    except Exception as e:
        print(f"[SetComplete] Redis publish failed: {e}")
        return RealtimeDataRes(success=False, message=str(e))


def calculate_damage(avg_emg: int, accuracy: int) -> int:
    """
    데미지 계산 공식

    데미지 = (근활성도 * 0.6 + 정확도 * 0.4) * 가중치

    - 근활성도 100, 정확도 100 → 최대 데미지 20
    - 근활성도 50, 정확도 80 → 중간 데미지 12
    """
    base_damage = (avg_emg * 0.6 + accuracy * 0.4) / 100
    weighted_damage = int(base_damage * 20)  # 최대 20 데미지
    return max(0, min(20, weighted_damage))


# ========== 상태 확인 ==========
@router.get("/api/v1/realtime/session/{user_id}")
async def get_active_session(user_id: int):
    """현재 활성 세션 조회"""
    session = await realtime_service.get_active_session(user_id)
    if session:
        return {"active": True, "session": session}
    return {"active": False, "session": None}
