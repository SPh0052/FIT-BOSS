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
import traceback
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
    """
    실시간 운동 데이터 Redis Pub/Sub 서비스

    듀얼 트랙 아키텍처:
    - 트랙 1 (영상): SET - 최신 프레임 1개만 유지 (지연 최소화)
    - 트랙 2 (데이터): LIST - 모든 지표 누적 저장 (분석용)
    """

    CHANNEL_PREFIX = "exercise:session"
    SESSION_DATA_KEY = "exercise:session_data"

    # 듀얼 트랙 키 prefix
    FRAME_KEY_PREFIX = "exercise:frame"      # 영상 트랙 (SET)
    METRICS_KEY_PREFIX = "exercise:data"     # 데이터 트랙 (LIST)
    REP_METRICS_KEY = "exercise:rep_data"    # Rep별 데이터 (분석용)
    SET_METRICS_KEY = "exercise:set_data"    # Set별 데이터 (분석용)

    def __init__(self):
        self.redis = redis_client

    def _get_channel(self, user_id: int) -> str:
        """사용자별 Redis 채널명 생성"""
        return f"{self.CHANNEL_PREFIX}:{user_id}"

    def _get_session_key(self, user_id: int, session_id: str) -> str:
        """세션 데이터 저장용 키"""
        return f"{self.SESSION_DATA_KEY}:{user_id}:{session_id}"

    def _get_frame_key(self, user_id: int) -> str:
        """영상 트랙 키 (최신 프레임만 유지)"""
        return f"{self.FRAME_KEY_PREFIX}:{user_id}"

    def _get_metrics_key(self, user_id: int, session_id: str) -> str:
        """데이터 트랙 키 (모든 지표 누적)"""
        return f"{self.METRICS_KEY_PREFIX}:{user_id}:{session_id}"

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
            print(f"[RealtimeService] Session start failed: {type(e).__name__}: {e}")
            traceback.print_exc()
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

    # ========== 프론트엔드 실시간 데이터 (듀얼 트랙) ==========
    async def accumulate_frontend_data(
        self,
        user_id: int,
        session_id: str,
        emg: int,
        accuracy: int,
        rep_count: int
    ):
        """
        [데이터 트랙] 프론트엔드용 실시간 데이터 누적 (매 프레임)

        - RPUSH로 모든 데이터 누적 저장
        - 세션 종료 시 평균 계산에 사용
        - 절대 유실되지 않음
        """
        key = self._get_metrics_key(user_id, session_id)
        record = {
            "timestamp": datetime.now().isoformat(),
            "avg_emg": emg,
            "accuracy": accuracy,
            "rep_count": rep_count
        }
        await self.redis.rpush(key, json.dumps(record))
        await self.redis.expire(key, 3600)  # 1시간 TTL

    async def set_latest_frame(self, user_id: int, frame_data: str, timestamp: str):
        """
        [영상 트랙] 최신 프레임만 유지 (SET - 덮어쓰기)

        - 지연 방지를 위해 최신 프레임 1개만 유지
        - 이전 프레임은 자동으로 덮어씌워짐
        """
        key = self._get_frame_key(user_id)
        data = {
            "frame": frame_data,
            "timestamp": timestamp
        }
        await self.redis.set(key, json.dumps(data), ex=60)  # 60초 TTL

    async def get_latest_frame(self, user_id: int) -> Optional[Dict[str, Any]]:
        """[영상 트랙] 최신 프레임 조회"""
        key = self._get_frame_key(user_id)
        data = await self.redis.get(key)
        return json.loads(data) if data else None

    async def get_and_delete_latest_frame(self, user_id: int) -> Optional[Dict[str, Any]]:
        """
        [영상 트랙] 최신 프레임 조회 후 즉시 삭제 (큐 쌓임 방지)

        - 프레임을 가져온 즉시 삭제하여 지연 누적 방지
        - GET + DEL 방식 (Redis 6.2 미만 호환)
        """
        key = self._get_frame_key(user_id)
        try:
            data = await self.redis.get(key)
            if data:
                await self.redis.delete(key)
                return json.loads(data)
            return None
        except Exception as e:
            print(f"[RealtimeService] get_and_delete_latest_frame error: {e}")
            return None

    # ========== 구간별 평균 계산 (Rep/Set 완료 시) ==========
    async def calculate_session_averages(
        self,
        user_id: int,
        session_id: str,
        start_index: int = 0,
        end_index: int = -1
    ) -> Dict[str, Any]:
        """
        [데이터 트랙] 특정 구간의 평균값 계산

        Args:
            start_index: 시작 인덱스 (0 = 처음부터)
            end_index: 종료 인덱스 (-1 = 끝까지)

        Returns:
            {"avg_emg": float, "avg_accuracy": float, "total_frames": int}
        """
        try:
            key = self._get_metrics_key(user_id, session_id)
            records_raw = await self.redis.lrange(key, start_index, end_index)

            if not records_raw:
                return {"avg_emg": 0, "avg_accuracy": 0, "total_frames": 0}

            total_emg = 0
            total_accuracy = 0
            count = 0

            for record in records_raw:
                try:
                    data = json.loads(record)
                    total_emg += data.get("avg_emg", 0)
                    total_accuracy += data.get("accuracy", 0)
                    count += 1
                except json.JSONDecodeError:
                    continue

            if count == 0:
                return {"avg_emg": 0, "avg_accuracy": 0, "total_frames": 0}

            return {
                "avg_emg": round(total_emg / count, 2),
                "avg_accuracy": round(total_accuracy / count, 2),
                "total_frames": count
            }

        except Exception as e:
            print(f"[RealtimeService] Average calculation failed: {e}")
            return {"avg_emg": 0, "avg_accuracy": 0, "total_frames": 0}

    async def get_metrics_count(self, user_id: int, session_id: str) -> int:
        """[데이터 트랙] 현재까지 누적된 데이터 개수 조회"""
        key = self._get_metrics_key(user_id, session_id)
        return await self.redis.llen(key) or 0

    async def cleanup_session_data(self, user_id: int, session_id: str):
        """
        [정리] 세션 종료 후 Redis 데이터 삭제

        - 영상 트랙 키 삭제
        - 데이터 트랙 키 삭제
        - 메모리 관리용
        """
        try:
            frame_key = self._get_frame_key(user_id)
            metrics_key = self._get_metrics_key(user_id, session_id)
            session_key = self._get_session_key(user_id, session_id)

            await self.redis.delete(frame_key)
            await self.redis.delete(metrics_key)
            await self.redis.delete(session_key)

            print(f"[RealtimeService] Cleaned up data for user {user_id}, session {session_id}")

        except Exception as e:
            print(f"[RealtimeService] Cleanup failed: {e}")


# 전역 서비스 인스턴스
realtime_service = RealtimeExerciseService()
