"""
Fit-Boss 실시간 운동 추론 통합 스크립트

기능:
1. 매 프레임: 자세 정확도 + 근활성도 추론 → 프론트엔드로 전송
2. Rep 완료: 피크치(Max EMG, Max Accuracy) 저장
3. 세트 완료 (3회): Redis로 Total Damage 전송 → Unity
4. 게임 종료: 세션 평균값 → 백엔드 DB 저장

사용법:
    python realtime_exercise_runner.py --exercise squat --user_id 1 --session_id log_123
"""

import os
import sys
import cv2
import time
import json
import asyncio
import argparse
import threading
import numpy as np
from typing import Optional, Dict, List, Tuple, Any
from dataclasses import dataclass, field
from datetime import datetime
from collections import deque

import requests
import redis

# 경로 설정
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
AI_MODELS_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, AI_MODELS_DIR)
sys.path.insert(0, os.path.join(AI_MODELS_DIR, "camera"))
sys.path.insert(0, os.path.join(AI_MODELS_DIR, "Feedback_Squat"))
sys.path.insert(0, os.path.join(AI_MODELS_DIR, "Feedback_Dumbbell"))
sys.path.insert(0, os.path.join(AI_MODELS_DIR, "Feedback_SideLunge"))

from config import (
    BASE_DAMAGE, REPS_PER_SET,
    BACKEND_URL, API_FRONTEND_DATA, API_SESSION_START, API_SESSION_END,
    REDIS_HOST, REDIS_PORT, REDIS_CHANNEL_PREFIX,
    CAMERA_INDEX, EXERCISE_CONFIG,
)
from accuracy_scorer import get_accuracy_scorer
from emg_predictor import get_emg_predictor


# ============================================================
# 데이터 구조
# ============================================================

@dataclass
class RepData:
    """1회(Rep) 동안의 피크 데이터"""
    max_emg: int = 0
    max_accuracy: int = 0

    def get_damage(self) -> int:
        """이 Rep의 데미지 계산 (정수)"""
        return int(BASE_DAMAGE * (self.max_emg / 100) * (self.max_accuracy / 100))


@dataclass
class SetData:
    """1세트 동안의 데이터"""
    reps: List[RepData] = field(default_factory=list)
    current_rep: Optional[RepData] = None

    def start_rep(self):
        """새로운 Rep 시작"""
        self.current_rep = RepData()

    def complete_rep(self):
        """Rep 완료 - 피크 데이터 저장"""
        if self.current_rep:
            self.reps.append(self.current_rep)
            self.current_rep = None

    def update_peak(self, emg: int, accuracy: int):
        """현재 Rep의 피크값 업데이트"""
        if self.current_rep:
            self.current_rep.max_emg = max(self.current_rep.max_emg, emg)
            self.current_rep.max_accuracy = max(self.current_rep.max_accuracy, accuracy)

    def get_total_damage(self) -> int:
        """세트 전체 데미지 합산 (정수)"""
        return sum(rep.get_damage() for rep in self.reps)

    def is_complete(self) -> bool:
        """세트 완료 여부 (3회)"""
        return len(self.reps) >= REPS_PER_SET

    def reset(self):
        """세트 데이터 초기화"""
        self.reps = []
        self.current_rep = None


@dataclass
class SessionData:
    """전체 세션 데이터 (평균 계산용)"""
    all_emg: List[int] = field(default_factory=list)
    all_accuracy: List[int] = field(default_factory=list)
    total_reps: int = 0
    total_sets: int = 0
    total_damage: int = 0

    def add_frame_data(self, emg: int, accuracy: int):
        """프레임 데이터 누적"""
        self.all_emg.append(emg)
        self.all_accuracy.append(accuracy)

    def add_set_damage(self, damage: int):
        """세트 데미지 누적"""
        self.total_damage += damage
        self.total_sets += 1

    def get_avg_emg(self) -> float:
        """평균 근활성도"""
        return sum(self.all_emg) / len(self.all_emg) if self.all_emg else 0

    def get_avg_accuracy(self) -> float:
        """평균 정확도"""
        return sum(self.all_accuracy) / len(self.all_accuracy) if self.all_accuracy else 0


# ============================================================
# MediaPipe 관절 인덱스 → Joint Dict 변환
# ============================================================

# MediaPipe landmark 인덱스
MP_LANDMARKS = {
    'L_Shoulder': 11, 'R_Shoulder': 12,
    'L_Elbow': 13, 'R_Elbow': 14,
    'L_Wrist': 15, 'R_Wrist': 16,
    'L_Hip': 23, 'R_Hip': 24,
    'L_Knee': 25, 'R_Knee': 26,
    'L_Ankle': 27, 'R_Ankle': 28,
    'L_Foot': 31, 'R_Foot': 32,
}


def landmarks_to_joints(landmarks: List) -> Dict[str, np.ndarray]:
    """MediaPipe landmarks를 EMG predictor용 joints dict로 변환"""
    joints = {}
    for name, idx in MP_LANDMARKS.items():
        if idx < len(landmarks):
            joints[name] = np.array(landmarks[idx], dtype=np.float32)
    return joints


# ============================================================
# 메인 실행 클래스
# ============================================================

class RealtimeExerciseRunner:
    """
    실시간 운동 추론 통합 실행기

    통신 분기:
    1. 프론트엔드: 매 프레임 HTTP POST (EMG, Accuracy)
    2. Unity: 세트 완료 시 Redis Publish (Total Damage)
    3. 백엔드: 게임 종료 시 HTTP POST (평균값)
    """

    def __init__(
        self,
        exercise_type: str,
        user_id: int,
        session_id: str,
        camera_index: int = CAMERA_INDEX
    ):
        self.exercise_type = exercise_type
        self.user_id = user_id
        self.session_id = session_id
        self.camera_index = camera_index

        # 운동 설정
        self.config = EXERCISE_CONFIG.get(exercise_type)
        if not self.config:
            raise ValueError(f"Unknown exercise: {exercise_type}")

        self.sports_id = self.config["sports_id"]

        # 스코어러 & 예측기
        self.accuracy_scorer = get_accuracy_scorer(exercise_type)
        self.emg_predictor = get_emg_predictor(exercise_type)

        # 데이터 트래커
        self.set_data = SetData()
        self.session_data = SessionData()

        # Redis 클라이언트
        self.redis_client = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            decode_responses=True
        )

        # 상태 추적
        self.prev_phase = "UNKNOWN"
        self.seen_bottom = False
        self.is_running = False
        self.rep_in_progress = False

        # 피드백 엔진 (운동별로 다름)
        self.feedback_engine = self._load_feedback_engine()

    def _load_feedback_engine(self):
        """운동별 피드백 엔진 로드"""
        try:
            if self.exercise_type == "squat":
                from realtime_squat_feedback import RealtimeSquatFeedback
                return RealtimeSquatFeedback(self.camera_index)
            # 다른 운동은 추후 추가
            return None
        except ImportError as e:
            print(f"[WARN] Failed to load feedback engine: {e}")
            return None

    # ========================================================
    # 통신 메서드
    # ========================================================

    def send_to_frontend(self, left_emg: int, right_emg: int, accuracy: int, rep_count: int, set_count: int):
        """
        [프론트엔드] 매 프레임 실시간 데이터 전송

        데이터: 좌/우 EMG, Accuracy → 막대그래프 표시용
        """
        try:
            data = {
                "user_id": self.user_id,
                "session_id": self.session_id,
                "sports_id": self.sports_id,
                "left_emg": left_emg,
                "right_emg": right_emg,
                "accuracy": accuracy,
                "rep_count": rep_count,
                "set_count": set_count,
                "timestamp": datetime.now().isoformat()
            }

            url = f"{BACKEND_URL}{API_FRONTEND_DATA}"
            response = requests.post(url, json=data, timeout=0.5)

            if response.status_code != 200:
                print(f"[WARN] Frontend send failed: {response.status_code}")

        except requests.exceptions.RequestException as e:
            # 네트워크 오류는 무시 (실시간성 유지)
            pass

    def publish_to_unity(self, total_damage: int, set_count: int):
        """
        [Unity] 세트 완료 시 Redis Publish

        데이터: Total Damage (정수) → 보스 HP 감소
        """
        try:
            channel = f"{REDIS_CHANNEL_PREFIX}:{self.user_id}"

            message = {
                "type": "SET_COMPLETE",
                "user_id": self.user_id,
                "session_id": self.session_id,
                "set_count": set_count,
                "total_damage": total_damage,  # 정수!
                "timestamp": datetime.now().isoformat()
            }

            self.redis_client.publish(channel, json.dumps(message))
            print(f"[Redis] Published to {channel}: damage={total_damage}")

        except redis.RedisError as e:
            print(f"[ERROR] Redis publish failed: {e}")

    def send_session_end(self):
        """
        [백엔드] 게임 종료 시 세션 평균값 전송

        데이터: 평균 EMG, 평균 Accuracy → DB 저장
        """
        try:
            data = {
                "user_id": self.user_id,
                "session_id": self.session_id,
                "avg_emg": round(self.session_data.get_avg_emg(), 2),
                "avg_accuracy": round(self.session_data.get_avg_accuracy(), 2),
                "total_reps": self.session_data.total_reps,
                "total_sets": self.session_data.total_sets,
                "total_damage": self.session_data.total_damage
            }

            url = f"{BACKEND_URL}{API_SESSION_END}"
            response = requests.post(url, json=data, timeout=5)

            if response.status_code == 200:
                print(f"[Backend] Session end sent successfully")
                print(f"  - Avg EMG: {data['avg_emg']}")
                print(f"  - Avg Accuracy: {data['avg_accuracy']}")
                print(f"  - Total Damage: {data['total_damage']}")
            else:
                print(f"[ERROR] Session end failed: {response.status_code}")

        except requests.exceptions.RequestException as e:
            print(f"[ERROR] Session end request failed: {e}")

    # ========================================================
    # Rep/Set 관리
    # ========================================================

    def on_rep_start(self):
        """Rep 시작 시 호출"""
        self.set_data.start_rep()
        self.rep_in_progress = True
        print(f"[Rep] Started (Set {self.session_data.total_sets + 1})")

    def on_rep_complete(self):
        """Rep 완료 시 호출"""
        self.set_data.complete_rep()
        self.session_data.total_reps += 1
        self.rep_in_progress = False

        current_reps = len(self.set_data.reps)
        print(f"[Rep] Completed: {current_reps}/{REPS_PER_SET}")

        # 세트 완료 체크 (3회)
        if self.set_data.is_complete():
            self.on_set_complete()

    def on_set_complete(self):
        """세트 완료 시 호출 (3회 완료)"""
        total_damage = self.set_data.get_total_damage()
        set_count = self.session_data.total_sets + 1

        print(f"\n{'='*50}")
        print(f"[SET {set_count} COMPLETE]")
        print(f"  - Reps: {len(self.set_data.reps)}")

        for i, rep in enumerate(self.set_data.reps):
            print(f"  - Rep {i+1}: EMG={rep.max_emg}, Acc={rep.max_accuracy}, Dmg={rep.get_damage()}")

        print(f"  - Total Damage: {total_damage}")
        print(f"{'='*50}\n")

        # Unity로 데미지 전송 (Redis)
        self.publish_to_unity(total_damage, set_count)

        # 세션 데이터 업데이트
        self.session_data.add_set_damage(total_damage)

        # 세트 데이터 초기화
        self.set_data.reset()

    # ========================================================
    # 메인 실행 루프
    # ========================================================

    def process_frame(self, landmarks, img_width, img_height) -> Tuple[int, int, int, str]:
        """
        한 프레임 처리

        Returns:
            (left_emg, right_emg, accuracy, phase)
        """
        if self.feedback_engine is None:
            # 피드백 엔진 없으면 기본값 (EMG는 모델로 계산)
            joints = landmarks_to_joints(landmarks)
            left_emg, right_emg = self.emg_predictor.predict(joints)
            return left_emg, right_emg, 80, "UNKNOWN"

        # 피드백 엔진으로 자세 분석
        result = self.feedback_engine.process_frame(landmarks, img_width, img_height)

        if result is None:
            joints = landmarks_to_joints(landmarks)
            left_emg, right_emg = self.emg_predictor.predict(joints)
            return left_emg, right_emg, 80, "UNKNOWN"

        phase = result.get("phase", "UNKNOWN")
        feats = result.get("features", {})
        flags = result.get("flags", {})

        # 자세 정확도 계산
        accuracy = self.accuracy_scorer.calculate_from_features(feats, flags, phase)

        # 근활성도 예측 (실제 모델 사용)
        joints = landmarks_to_joints(landmarks)
        left_emg, right_emg = self.emg_predictor.predict(joints)

        # Rep 상태 관리
        self._update_rep_state(phase)

        return left_emg, right_emg, accuracy, phase

    def _update_rep_state(self, phase: str):
        """Rep 상태 업데이트 (Phase 기반)"""
        # 스쿼트: READY → DOWN → BOTTOM → UP → READY
        # BOTTOM을 지나 다시 READY/FINISH가 되면 1회 완료

        if phase == "BOTTOM":
            if not self.seen_bottom:
                self.seen_bottom = True
                if not self.rep_in_progress:
                    self.on_rep_start()

        elif phase in ("READY", "FINISH"):
            if self.seen_bottom:
                self.seen_bottom = False
                if self.rep_in_progress:
                    self.on_rep_complete()

        self.prev_phase = phase

    def run(self):
        """메인 실행"""
        print("\n" + "=" * 60)
        print(f"  Fit-Boss 실시간 운동 추론")
        print(f"  운동: {self.config['name']}")
        print(f"  User: {self.user_id} | Session: {self.session_id}")
        print("=" * 60)
        print(f"  - 1세트 = {REPS_PER_SET}회")
        print(f"  - 기본 데미지 = {BASE_DAMAGE}")
        print("  - 종료: 'q' 키")
        print("=" * 60 + "\n")

        # 카메라 초기화
        cap = cv2.VideoCapture(self.camera_index)
        if not cap.isOpened():
            print("[ERROR] Camera not found")
            return

        # MediaPipe 초기화
        import mediapipe as mp
        mp_pose = mp.solutions.pose
        mp_drawing = mp.solutions.drawing_utils
        pose = mp_pose.Pose(
            static_image_mode=False,
            model_complexity=1,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5
        )

        self.is_running = True
        frame_count = 0

        try:
            while self.is_running:
                ret, frame = cap.read()
                if not ret:
                    break

                frame = cv2.flip(frame, 1)  # 좌우 반전
                h, w = frame.shape[:2]

                # MediaPipe 처리
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                results = pose.process(rgb)

                left_emg, right_emg, accuracy = 0, 0, 80  # 기본값
                phase = "UNKNOWN"

                if results.pose_landmarks:
                    landmarks = [
                        [lm.x * w, lm.y * h, lm.z * w]
                        for lm in results.pose_landmarks.landmark
                    ]

                    left_emg, right_emg, accuracy, phase = self.process_frame(landmarks, w, h)

                    # 평균 EMG (피크 계산용)
                    avg_emg = (left_emg + right_emg) // 2

                    # 피크값 업데이트
                    if self.rep_in_progress:
                        self.set_data.update_peak(avg_emg, accuracy)

                    # 세션 데이터 누적
                    self.session_data.add_frame_data(avg_emg, accuracy)

                    # 스켈레톤 그리기
                    mp_drawing.draw_landmarks(
                        frame,
                        results.pose_landmarks,
                        mp_pose.POSE_CONNECTIONS
                    )

                # 프론트엔드로 전송 (매 5프레임마다)
                if frame_count % 5 == 0:
                    threading.Thread(
                        target=self.send_to_frontend,
                        args=(left_emg, right_emg, accuracy, self.session_data.total_reps,
                              self.session_data.total_sets + 1),
                        daemon=True
                    ).start()

                # 화면 표시
                self._draw_overlay(frame, left_emg, right_emg, accuracy, phase)
                cv2.imshow("Fit-Boss Exercise", frame)

                if cv2.waitKey(1) & 0xFF == ord('q'):
                    break

                frame_count += 1

        finally:
            self.is_running = False
            cap.release()
            cv2.destroyAllWindows()
            pose.close()

            # 게임 종료 처리
            print("\n[Session End] Sending summary to backend...")
            self.send_session_end()

    def _draw_overlay(self, frame, left_emg: int, right_emg: int, accuracy: int, phase: str):
        """화면 오버레이"""
        h, w = frame.shape[:2]
        avg_emg = (left_emg + right_emg) // 2

        # 상단 정보 바
        cv2.rectangle(frame, (0, 0), (w, 100), (0, 0, 0), -1)

        # Phase
        phase_color = {
            "READY": (0, 255, 0),
            "DOWN": (255, 255, 0),
            "BOTTOM": (0, 0, 255),
            "UP": (255, 165, 0),
        }.get(phase, (128, 128, 128))
        cv2.putText(frame, f"Phase: {phase}", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, phase_color, 2)

        # Rep/Set 카운트
        current_reps = len(self.set_data.reps)
        if self.rep_in_progress:
            current_reps += 1
        cv2.putText(frame, f"Rep: {current_reps}/{REPS_PER_SET}", (10, 60),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.putText(frame, f"Set: {self.session_data.total_sets + 1}", (150, 60),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

        # EMG / Accuracy 텍스트 (좌/우 EMG 표시)
        cv2.putText(frame, f"EMG L:{left_emg} R:{right_emg}", (10, 90),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
        cv2.putText(frame, f"Accuracy: {accuracy}", (220, 90),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

        # EMG 막대 (평균값 사용)
        bar_width = int((w - 40) * avg_emg / 100)
        cv2.rectangle(frame, (20, h - 60), (20 + bar_width, h - 40), (0, 255, 255), -1)
        cv2.rectangle(frame, (20, h - 60), (w - 20, h - 40), (100, 100, 100), 2)
        cv2.putText(frame, "EMG", (w - 80, h - 45),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)

        # Accuracy 막대
        bar_width = int((w - 40) * accuracy / 100)
        cv2.rectangle(frame, (20, h - 30), (20 + bar_width, h - 10), (0, 255, 0), -1)
        cv2.rectangle(frame, (20, h - 30), (w - 20, h - 10), (100, 100, 100), 2)
        cv2.putText(frame, "ACC", (w - 80, h - 15),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)

        # 현재 Rep 피크값 표시 (진행 중일 때)
        if self.rep_in_progress and self.set_data.current_rep:
            rep = self.set_data.current_rep
            cv2.putText(frame, f"Peak EMG: {rep.max_emg} | Peak Acc: {rep.max_accuracy}",
                        (380, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 200, 100), 2)


# ============================================================
# 엔트리 포인트
# ============================================================

def main():
    parser = argparse.ArgumentParser(description="Fit-Boss Realtime Exercise Runner")
    parser.add_argument("--exercise", "-e", type=str, default="squat",
                        choices=["squat", "dumbbell_curl", "side_lunge"],
                        help="운동 종류 (default: squat)")
    parser.add_argument("--user_id", "-u", type=int, default=1,
                        help="사용자 ID (default: 1)")
    parser.add_argument("--session_id", "-s", type=str, default=None,
                        help="세션 ID (default: auto-generate)")
    parser.add_argument("--camera", "-c", type=int, default=0,
                        help="카메라 인덱스 (default: 0)")
    parser.add_argument("--base_damage", "-d", type=int, default=None,
                        help=f"기본 데미지 (default: {BASE_DAMAGE})")

    args = parser.parse_args()

    # 기본 데미지 오버라이드
    if args.base_damage:
        import config
        config.BASE_DAMAGE = args.base_damage
        print(f"[Config] BASE_DAMAGE set to {args.base_damage}")

    # 세션 ID 자동 생성
    session_id = args.session_id or f"session_{int(time.time())}"

    # 실행
    runner = RealtimeExerciseRunner(
        exercise_type=args.exercise,
        user_id=args.user_id,
        session_id=session_id,
        camera_index=args.camera
    )

    runner.run()


if __name__ == "__main__":
    main()
