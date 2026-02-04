# services/realtime_service.py
"""
실시간 운동 데이터 스트리밍 서비스 (Redis Pub/Sub)

데이터 흐름:
- AI 모델 → Redis Publish → Unity Subscribe (0.5초 주기)
- 실시간 보스 HP 감소용 휘발성 데이터

채널 형식: exercise:session:{user_id}
"""
import json
import asyncio
from datetime import datetime
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, asdict
from db.database import redis_client


# ========== 데이터 구조 정의 ==========
@dataclass
class RealtimeExerciseData:
    """실시간 운동 데이터 (0.5초마다 전송)"""
    user_id: int
    session_id: str
    sports_id: int
    timestamp: str

    # 근활성도 (EMG)
    left_emg: int          # 왼쪽 근활성도 (0-100)
    right_emg: int         # 오른쪽 근활성도 (0-100)
    avg_emg: int           # 평균 근활성도

    # 자세 정확도
    accuracy: int          # 자세 정확도 (0-100)

    # 운동 통계
    rep_count: int         # 현재까지 수행한 횟수
    set_count: int         # 현재 세트 수

    # 게임용 데이터
    damage: int            # 이번 틱에서 입힌 데미지
    is_valid_rep: bool     # 유효한 반복인지


@dataclass
class SessionSummary:
    """세션 종료 시 요약 데이터"""
    user_id: int
    session_id: str
    sports_id: int

    total_reps: int
    total_sets: int
    avg_emg: float
    avg_accuracy: float
    total_damage: int
    duration_seconds: int
    burned_calories: float


class RealtimeExerciseService:
    """실시간 운동 데이터 Redis Pub/Sub 서비스"""

    CHANNEL_PREFIX = "exercise:session"
    SESSION_DATA_KEY = "exercise:session_data"

    def __init__(self):
        self.redis = redis_client

    def _get_channel(self, user_id: int) -> str:
        """사용자별 Redis 채널명 생성"""
        return f"{self.CHANNEL_PREFIX}:{user_id}"

    def _get_session_key(self, user_id: int, session_id: str) -> str:
        """세션 데이터 저장용 키"""
        return f"{self.SESSION_DATA_KEY}:{user_id}:{session_id}"

    # ========== Publish (AI → Redis) ==========
    async def publish_exercise_data(self, data: RealtimeExerciseData) -> bool:
        """
        실시간 운동 데이터를 Redis로 Publish

        Args:
            data: 실시간 운동 데이터

        Returns:
            성공 여부
        """
        try:
            channel = self._get_channel(data.user_id)
            message = json.dumps(asdict(data), ensure_ascii=False)

            # Pub/Sub으로 전송
            await self.redis.publish(channel, message)

            # 세션 데이터 누적 (나중에 평균 계산용)
            await self._accumulate_session_data(data)

            return True
        except Exception as e:
            print(f"[RealtimeService] Publish 실패: {e}")
            return False

    async def _accumulate_session_data(self, data: RealtimeExerciseData):
        """세션 데이터 누적 (Redis List에 저장)"""
        key = self._get_session_key(data.user_id, data.session_id)
        record = {
            "timestamp": data.timestamp,
            "left_emg": data.left_emg,
            "right_emg": data.right_emg,
            "avg_emg": data.avg_emg,
            "accuracy": data.accuracy,
            "damage": data.damage,
            "rep_count": data.rep_count
        }
        await self.redis.rpush(key, json.dumps(record))
        # 1시간 후 자동 삭제 (TTL)
        await self.redis.expire(key, 3600)

    # ========== Subscribe (Redis → Unity) ==========
    async def subscribe_exercise_data(self, user_id: int):
        """
        실시간 운동 데이터 Subscribe (Generator)

        Unity WebSocket에서 사용:
        async for data in service.subscribe_exercise_data(user_id):
            await websocket.send_json(data)
        """
        channel = self._get_channel(user_id)
        pubsub = self.redis.pubsub()

        try:
            await pubsub.subscribe(channel)
            print(f"[RealtimeService] Subscribed to {channel}")

            async for message in pubsub.listen():
                if message["type"] == "message":
                    data = json.loads(message["data"])
                    yield data

        except asyncio.CancelledError:
            print(f"[RealtimeService] Subscription cancelled for {channel}")
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.close()

    # ========== Session Management ==========
    async def start_session(self, user_id: int, session_id: str, sports_id: int) -> bool:
        """운동 세션 시작"""
        try:
            session_info = {
                "user_id": user_id,
                "session_id": session_id,
                "sports_id": sports_id,
                "started_at": datetime.now().isoformat(),
                "status": "active"
            }
            key = f"exercise:active_session:{user_id}"
            await self.redis.set(key, json.dumps(session_info), ex=7200)  # 2시간 TTL
            print(f"[RealtimeService] Session started: {session_id}")
            return True
        except Exception as e:
            print(f"[RealtimeService] Session start failed: {e}")
            return False

    async def end_session(self, user_id: int, session_id: str) -> Optional[SessionSummary]:
        """
        운동 세션 종료 및 요약 데이터 계산

        Returns:
            세션 요약 데이터 (DB 저장용)
        """
        try:
            # 누적 데이터 조회
            key = self._get_session_key(user_id, session_id)
            records_raw = await self.redis.lrange(key, 0, -1)

            if not records_raw:
                print(f"[RealtimeService] No session data found: {session_id}")
                return None

            records = [json.loads(r) for r in records_raw]

            # 평균값 계산
            total_emg = sum(r["avg_emg"] for r in records)
            total_accuracy = sum(r["accuracy"] for r in records)
            total_damage = sum(r["damage"] for r in records)
            count = len(records)

            # 최대 rep_count가 총 횟수
            max_rep = max(r["rep_count"] for r in records) if records else 0

            # 세션 정보 조회
            session_key = f"exercise:active_session:{user_id}"
            session_info_raw = await self.redis.get(session_key)
            session_info = json.loads(session_info_raw) if session_info_raw else {}

            started_at = datetime.fromisoformat(session_info.get("started_at", datetime.now().isoformat()))
            duration = int((datetime.now() - started_at).total_seconds())

            summary = SessionSummary(
                user_id=user_id,
                session_id=session_id,
                sports_id=session_info.get("sports_id", 0),
                total_reps=max_rep,
                total_sets=1,  # TODO: 세트 카운팅 로직 추가
                avg_emg=round(total_emg / count, 2) if count > 0 else 0,
                avg_accuracy=round(total_accuracy / count, 2) if count > 0 else 0,
                total_damage=total_damage,
                duration_seconds=duration,
                burned_calories=0.0  # TODO: 칼로리 계산 로직 추가
            )

            # 세션 데이터 정리
            await self.redis.delete(key)
            await self.redis.delete(session_key)

            print(f"[RealtimeService] Session ended: {session_id}, avg_emg={summary.avg_emg}")
            return summary

        except Exception as e:
            print(f"[RealtimeService] Session end failed: {e}")
            return None

    async def get_active_session(self, user_id: int) -> Optional[Dict[str, Any]]:
        """현재 활성화된 세션 조회"""
        key = f"exercise:active_session:{user_id}"
        data = await self.redis.get(key)
        return json.loads(data) if data else None

    # ========== 프론트엔드 실시간 데이터 (세트 단위 구조용) ==========
    async def accumulate_frontend_data(
        self,
        user_id: int,
        session_id: str,
        emg: int,
        accuracy: int,
        rep_count: int
    ):
        """
        프론트엔드용 실시간 데이터 누적 (매 프레임)

        세션 종료 시 평균 계산에 사용됩니다.
        Redis Publish는 하지 않습니다 (세트 완료 시에만 Publish).
        """
        key = self._get_session_key(user_id, session_id)
        record = {
            "timestamp": datetime.now().isoformat(),
            "avg_emg": emg,
            "accuracy": accuracy,
            "rep_count": rep_count
        }
        await self.redis.rpush(key, json.dumps(record))
        await self.redis.expire(key, 3600)  # 1시간 TTL


# 전역 서비스 인스턴스
realtime_service = RealtimeExerciseService()
