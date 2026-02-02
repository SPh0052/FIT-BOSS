"""
실시간 스쿼트 자세 피드백

카메라에서 MediaPipe로 관절을 추출하고, 실시간으로 피드백을 제공합니다.
"""

import os
import sys
import cv2
import numpy as np
import pickle
from collections import deque

# 경로 설정
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CAMERA_DIR = os.path.join(os.path.dirname(SCRIPT_DIR), "camera")
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, CAMERA_DIR)

from pose_extractor import PoseExtractor
from mediapipe_to_vibe import convert_mediapipe_to_vibe49, normalize_to_3d_meters
from label_squat_3d import (
    get_knee_angles, get_avg_knee_angle,
    classify_phase_with_context, compute_features, compute_flags,
    READY_THRESH, BOTTOM_THRESH,
)


class RealtimeSquatFeedback:
    def __init__(self, camera_index=0):
        self.extractor = PoseExtractor(camera_index=camera_index)
        self.models = self.load_models()

        # 상태 추적
        self.ref_frame = None  # 기준 자세
        self.prev_phase = "UNKNOWN"
        self.prev_angle = None
        self.current_rep = 0
        self.seen_bottom = False

        # 히스토리 (부드러운 전환용)
        self.phase_history = deque(maxlen=5)
        self.feedback_history = deque(maxlen=3)

        # 통계
        self.total_reps = 0
        self.rep_scores = []

    def load_models(self):
        """Phase별 이상 탐지 모델 로드"""
        models = {}
        models_dir = os.path.join(SCRIPT_DIR, "models")

        for phase in ["READY", "DOWN", "BOTTOM", "UP"]:
            model_path = os.path.join(models_dir, f"anomaly_{phase}.pkl")
            scaler_path = os.path.join(models_dir, f"scaler_{phase}.pkl")

            if os.path.exists(model_path) and os.path.exists(scaler_path):
                with open(model_path, "rb") as f:
                    model = pickle.load(f)
                with open(scaler_path, "rb") as f:
                    scaler = pickle.load(f)
                models[phase] = (model, scaler)

        return models

    def process_frame(self, landmarks, img_width, img_height):
        """한 프레임 처리 - 피드백 생성"""
        # MediaPipe → VIBE 49관절
        vibe_joints = convert_mediapipe_to_vibe49(landmarks, img_width, img_height)
        vibe_3d = normalize_to_3d_meters(vibe_joints, img_width, img_height, depth_scale=1.0)

        # 무릎 각도
        avg_angle = get_avg_knee_angle(vibe_3d)

        if np.isnan(avg_angle):
            return None

        # Phase 분류
        phase = classify_phase_with_context(avg_angle, self.prev_phase, self.prev_angle)
        self.phase_history.append(phase)

        # 기준 자세 설정 (첫 READY)
        if self.ref_frame is None and phase == "READY":
            self.ref_frame = vibe_3d.copy()

        if self.ref_frame is None:
            return {"phase": phase, "feedback": ["기준 자세를 잡아주세요 (서있는 자세)"]}

        # Features 계산
        feats = compute_features(vibe_3d, self.ref_frame)
        flags = compute_flags(feats, phase)

        # 피드백 생성
        feedback = self.generate_feedback(feats, flags, phase)

        # Rep 카운팅
        if phase == "BOTTOM":
            self.seen_bottom = True
        elif phase in ("READY", "FINISH") and self.seen_bottom:
            self.current_rep += 1
            self.total_reps += 1
            self.seen_bottom = False

        # 상태 업데이트
        self.prev_phase = phase
        self.prev_angle = avg_angle

        return {
            "phase": phase,
            "feedback": feedback,
            "rep": self.current_rep,
            "angle": avg_angle,
            "features": feats,
        }

    def generate_feedback(self, feats, flags, phase):
        """피드백 메시지 생성"""
        feedback = []

        if phase in ("DOWN", "BOTTOM", "UP"):
            # 1. 상체 숙임
            if flags.get("torso_upright") is False:
                feedback.append("과도하게 상체를 앞으로 숙이지 않도록 주의해주세요.")

            # 2. 허리 꺾임
            if flags.get("back_not_rounded") is False:
                feedback.append("허리가 꺾이지 않도록 가슴을 펴고, 코어에 힘을 주세요.")

            # 3. 허리 과신전
            if flags.get("back_not_hyperextended") is False:
                feedback.append("허리를 세운다고 과도하게 꺾지 마세요.")

            # 4. 엉덩이 뒤로
            if flags.get("hip_not_too_back") is False:
                feedback.append("엉덩이를 너무 뒤로 빼지 말아 주세요.")

            # 5. 발 들림
            if flags.get("feet_grounded") is False:
                feedback.append("발이 지면에서 떨어지지 않도록 해주세요.")

        # 6. 무릎 안쪽 모임 (UP 구간)
        if phase in ("UP", "BOTTOM"):
            if flags.get("knee_tracking") is False:
                feedback.append("일어날 때 무릎이 안으로 모이지 않도록 해주세요.")

        # 중복 제거 및 최근 피드백 필터링
        feedback = list(set(feedback))

        # 최근에 보여준 피드백은 제외 (반복 방지)
        new_feedback = [f for f in feedback if f not in self.feedback_history]

        if new_feedback:
            self.feedback_history.extend(new_feedback[:2])  # 최대 2개만 추가
            return new_feedback[:2]

        return []

    def draw_overlay(self, frame, result):
        """화면에 피드백 오버레이"""
        if result is None:
            return frame

        h, w = frame.shape[:2]
        overlay = frame.copy()

        # 반투명 상단 바
        cv2.rectangle(overlay, (0, 0), (w, 120), (0, 0, 0), -1)
        frame = cv2.addWeighted(overlay, 0.6, frame, 0.4, 0)

        # Phase 표시
        phase = result.get("phase", "UNKNOWN")
        phase_color = {
            "READY": (0, 255, 0),
            "DOWN": (255, 255, 0),
            "BOTTOM": (0, 0, 255),
            "UP": (255, 165, 0),
            "FINISH": (0, 255, 0),
        }.get(phase, (128, 128, 128))

        cv2.putText(frame, f"Phase: {phase}", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, phase_color, 2)

        # Rep 카운트
        cv2.putText(frame, f"Reps: {result.get('rep', 0)}", (10, 60),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)

        # 무릎 각도
        angle = result.get("angle", 0)
        cv2.putText(frame, f"Knee: {angle:.1f}deg", (10, 90),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 2)

        # 피드백 메시지
        feedback = result.get("feedback", [])
        y_offset = 140
        for i, msg in enumerate(feedback[:3]):  # 최대 3개
            # 반투명 배경
            text_size = cv2.getTextSize(msg, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)[0]
            cv2.rectangle(frame, (5, y_offset - 25), (text_size[0] + 15, y_offset + 5),
                         (0, 0, 255), -1)
            cv2.rectangle(frame, (5, y_offset - 25), (text_size[0] + 15, y_offset + 5),
                         (255, 255, 255), 2)

            # 메시지
            cv2.putText(frame, msg, (10, y_offset),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
            y_offset += 40

        return frame

    def run(self):
        """실시간 피드백 실행"""
        self.extractor.start()
        print("=" * 60)
        print("  실시간 스쿼트 자세 피드백")
        print("=" * 60)
        print("  - 카메라 앞에서 스쿼트를 시작하세요")
        print("  - 먼저 서있는 자세(READY)를 잡아주세요")
        print("  - 종료: 'q' 키")
        print("=" * 60)

        while True:
            result = self.extractor.get_frame()
            if result is None:
                break

            frame = result['frame']
            landmarks = result['landmarks']

            feedback_result = None
            if landmarks:
                try:
                    feedback_result = self.process_frame(
                        landmarks,
                        frame.shape[1],
                        frame.shape[0]
                    )
                except Exception as e:
                    print(f"[ERROR] {e}")

            # 오버레이 그리기
            frame = self.draw_overlay(frame, feedback_result)

            # MediaPipe 스켈레톤 그리기
            if result['pose_landmarks']:
                import mediapipe as mp
                mp_drawing = mp.solutions.drawing_utils
                mp_pose = mp.solutions.pose
                mp_drawing.draw_landmarks(
                    frame,
                    result['pose_landmarks'],
                    mp_pose.POSE_CONNECTIONS,
                    mp_drawing.DrawingSpec(color=(0, 255, 0), thickness=2, circle_radius=2),
                    mp_drawing.DrawingSpec(color=(0, 0, 255), thickness=2, circle_radius=2)
                )

            cv2.imshow("Squat Feedback", frame)

            if cv2.waitKey(1) & 0xFF == ord('q'):
                break

        self.extractor.release()

        # 최종 통계
        print("\n" + "=" * 60)
        print(f"  총 완료한 Rep: {self.total_reps}개")
        print("=" * 60)


if __name__ == "__main__":
    feedback = RealtimeSquatFeedback(camera_index=0)
    feedback.run()
