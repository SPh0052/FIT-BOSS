"""
웹캠 → MediaPipe 3D → 실시간 사이드 런지 피드백

웹캠에서 MediaPipe Pose로 3D 관절 좌표를 추출하고,
label_side_lunge_3d.py의 분석 함수를 매 프레임 호출하여
실시간으로 화면에 피드백을 표시합니다.

Usage:
    python bridge_cam_side_lunge.py            # 웹캠 (기본 카메라, 좌우반전)
    python bridge_cam_side_lunge.py 1          # 카메라 인덱스 1
    python bridge_cam_side_lunge.py video.mp4  # 영상 파일 (반전 없음)

조작:
    q : 종료
    r : rep 카운터 리셋
"""

import sys
import os
import math

import cv2
import mediapipe as mp
import numpy as np

# label_side_lunge_3d 분석 함수 임포트
sys.path.insert(0, os.path.dirname(__file__))
from label_side_lunge_3d import (
    J, angle_3d, get_knee_angles, classify_phase_with_context,
    detect_lunge_direction, compute_features, compute_flags,
    STANDING_THRESH, BOTTOM_THRESH,
    FORWARD_LEAN_MAX, KNEE_OVER_TOE_MAX, PELVIS_LEVEL_MAX,
    OPPOSITE_KNEE_BEND, HEEL_LIFT_MAX,
)


# =============================
# MediaPipe 33-joint → VIBE 49-joint (OpenPose) 매핑
# =============================
# MediaPipe Pose landmark indices:
#   0=nose, 11=left_shoulder, 12=right_shoulder, 13=left_elbow, 14=right_elbow,
#   15=left_wrist, 16=right_wrist, 23=left_hip, 24=right_hip, 25=left_knee,
#   26=right_knee, 27=left_ankle, 28=right_ankle, 29=left_heel, 30=right_heel,
#   31=left_foot_index, 32=right_foot_index

MP_TO_VIBE = {
    # OpenPose body joints (0-14)
    0: 0,    # Nose → NOSE
    # 1: Neck → interpolated (L_Shoulder + R_Shoulder) / 2
    11: 5,   # L_Shoulder → L_SHOULDER
    12: 2,   # R_Shoulder → R_SHOULDER
    13: 6,   # L_Elbow → L_ELBOW
    14: 3,   # R_Elbow → R_ELBOW
    15: 7,   # L_Wrist → L_WRIST
    16: 4,   # R_Wrist → R_WRIST
    # 8: MidHip → interpolated (L_Hip + R_Hip) / 2
    23: 12,  # L_Hip → L_HIP
    24: 9,   # R_Hip → R_HIP
    25: 13,  # L_Knee → L_KNEE
    26: 10,  # R_Knee → R_KNEE
    27: 14,  # L_Ankle → L_ANKLE
    28: 11,  # R_Ankle → R_ANKLE
    # Foot landmarks
    31: 19,  # L_Foot_Index → L_BIG_TOE
    32: 22,  # R_Foot_Index → R_BIG_TOE
    29: 21,  # L_Heel → L_HEEL
    30: 24,  # R_Heel → R_HEEL
    # Eyes and ears
    2: 16,   # L_Eye → L_EYE
    5: 15,   # R_Eye → R_EYE
    7: 18,   # L_Ear → L_EAR
    8: 17,   # R_Ear → R_EAR
}

# 좌표 변환: MediaPipe는 [0,1] 정규화, Y는 아래가 양수
# VIBE는 Y가 위가 음수 (같은 방향)
# Z는 MediaPipe에서 깊이 (카메라에서 멀어질수록 음수)


def landmarks_to_frame(landmarks):
    """MediaPipe 33관절 → VIBE 49-joint 형식의 numpy array (49, 3)

    Side Lunge 분석에 필요한 관절만 채우고 나머지는 0으로 둠.
    좌표계: Y 음수=위, Y 양수=아래 (label_side_lunge_3d와 동일)
    """
    frame = np.zeros((49, 3), dtype=np.float32)

    # 직접 매핑되는 관절
    for mp_idx, vibe_idx in MP_TO_VIBE.items():
        lm = landmarks[mp_idx]
        # MediaPipe: x,y는 [0,1], z는 깊이 (상대값)
        # 변환: 중앙 기준으로 정규화, Y는 반전 없이 그대로 (아래가 양수)
        frame[vibe_idx] = np.array([
            lm[0] - 0.5,      # X: 중앙 기준 [-0.5, 0.5]
            lm[1] - 0.5,      # Y: 중앙 기준 [-0.5, 0.5] (아래가 양수)
            -lm[2],           # Z: MediaPipe는 멀면 음수, 우리는 멀면 양수
        ])

    # 보간 관절: Neck (index 1) = (L_Shoulder + R_Shoulder) / 2
    l_shoulder = landmarks[11]
    r_shoulder = landmarks[12]
    frame[J.NECK] = np.array([
        (l_shoulder[0] + r_shoulder[0]) / 2 - 0.5,
        (l_shoulder[1] + r_shoulder[1]) / 2 - 0.5,
        -(l_shoulder[2] + r_shoulder[2]) / 2,
    ])

    # 보간 관절: MidHip (index 8) = (L_Hip + R_Hip) / 2
    l_hip = landmarks[23]
    r_hip = landmarks[24]
    frame[J.MID_HIP] = np.array([
        (l_hip[0] + r_hip[0]) / 2 - 0.5,
        (l_hip[1] + r_hip[1]) / 2 - 0.5,
        -(l_hip[2] + r_hip[2]) / 2,
    ])

    # PELVIS_MPII (index 39) = MidHip과 동일하게 설정
    frame[J.PELVIS_MPII] = frame[J.MID_HIP].copy()

    return frame


# =============================
# 실시간 상태 추적
# =============================
class SideLungeTracker:
    """
    실시간 사이드 런지 rep 카운팅 + 피드백 상태.

    Rep 정의: RIGHT 1회 + LEFT 1회 = 1 rep
    Phase: START → DESCENT → BOTTOM → ASCENT → START (각 방향별)
    """

    def __init__(self):
        # Rep/Half-rep 카운트
        self.rep_count = 0        # 완전한 rep (RIGHT+LEFT)
        self.half_rep_count = 0   # 반쪽 rep (한쪽만 완료)
        self.right_done = False   # 현재 rep에서 RIGHT 완료
        self.left_done = False    # 현재 rep에서 LEFT 완료

        # 동작 상태
        self.started = False
        self.in_right = False     # RIGHT 동작 중
        self.in_left = False      # LEFT 동작 중
        self.seen_right_bottom = False
        self.seen_left_bottom = False

        # 기준 자세
        self.ref_frame = None

        # 현재 프레임 정보
        self.phase = "UNKNOWN"
        self.direction = "NONE"
        self.prev_phase = "UNKNOWN"
        self.prev_direction = "NONE"
        self.prev_moving_angle = None

        # 무릎 각도
        self.r_knee = None
        self.l_knee = None
        self.knee_angle_m = None  # 이동 측 (호환용)
        self.knee_angle_o = None  # 반대 측 (호환용)

        # 피드백
        self.feats = {}
        self.flags = {}
        self.feedback_msgs = []

    def reset(self):
        self.__init__()

    def update(self, landmarks):
        """한 프레임 처리 → 피드백 갱신."""
        frame = landmarks_to_frame(landmarks)

        # 1) 무릎 각도 계산
        self.r_knee, self.l_knee = get_knee_angles(frame)

        # 2) Phase + Direction 분류 (temporal context 사용)
        self.phase, self.direction = classify_phase_with_context(
            self.r_knee, self.l_knee,
            self.prev_phase, self.prev_direction,
            self.prev_moving_angle
        )

        # 이동 측 각도 저장 (다음 프레임용)
        if self.direction == "LEFT":
            moving_angle = self.l_knee
            self.knee_angle_m = self.l_knee
            self.knee_angle_o = self.r_knee
        elif self.direction == "RIGHT":
            moving_angle = self.r_knee
            self.knee_angle_m = self.r_knee
            self.knee_angle_o = self.l_knee
        else:
            moving_angle = min(self.r_knee, self.l_knee) if self.r_knee and self.l_knee else None
            self.knee_angle_m = self.l_knee
            self.knee_angle_o = self.r_knee

        # 3) 시작 감지
        if not self.started and self.phase == "START":
            self.started = True
            self.ref_frame = frame.copy()

        # 4) Rep 카운팅 로직
        if self.started:
            self._update_rep_state()

        # 5) 기준 자세가 없으면 현재 프레임 사용
        if self.ref_frame is None:
            self.ref_frame = frame.copy()

        # 6) features & flags
        self.feats = compute_features(frame, self.ref_frame, self.direction)
        self.feats["knee_angle_moving"] = self.knee_angle_m
        self.feats["knee_angle_opposite"] = self.knee_angle_o
        self.flags = compute_flags(self.feats, self.phase)

        # 7) 피드백 메시지 생성
        self._build_feedback()

        # 8) 이전 상태 저장
        self.prev_phase = self.phase
        self.prev_direction = self.direction
        self.prev_moving_angle = moving_angle

    def _update_rep_state(self):
        """Rep 카운팅 상태 업데이트"""
        ph = self.phase
        dr = self.direction

        # RIGHT 방향 진입
        if dr == "RIGHT" and not self.in_right:
            self.in_right = True
            self.in_left = False
            self.seen_right_bottom = False

        # LEFT 방향 진입
        if dr == "LEFT" and not self.in_left:
            self.in_left = True
            self.in_right = False
            self.seen_left_bottom = False

        # BOTTOM 도달
        if ph == "BOTTOM":
            if dr == "RIGHT":
                self.seen_right_bottom = True
            elif dr == "LEFT":
                self.seen_left_bottom = True

        # START 복귀 = 한쪽 동작 완료
        if ph == "START":
            # RIGHT 완료 체크
            if self.in_right and self.seen_right_bottom and not self.right_done:
                self.right_done = True
                self.half_rep_count += 1
                self.in_right = False
                self.seen_right_bottom = False

            # LEFT 완료 체크
            if self.in_left and self.seen_left_bottom and not self.left_done:
                self.left_done = True
                self.half_rep_count += 1
                self.in_left = False
                self.seen_left_bottom = False

            # 양쪽 모두 완료 = 1 rep
            if self.right_done and self.left_done:
                self.rep_count += 1
                self.right_done = False
                self.left_done = False

    def _build_feedback(self):
        msgs = []

        if self.flags.get("torso_upright") is False:
            lean = self.feats.get("forward_lean", 0)
            msgs.append(f"상체 기울임 ({lean:.2f})")

        if self.flags.get("knee_safe") is False:
            kot = self.feats.get("knee_over_toe", 0)
            msgs.append(f"무릎 돌출 ({kot:.2f})")

        if self.flags.get("pelvis_stable") is False:
            pl = self.feats.get("pelvis_level", 0)
            msgs.append(f"골반 불균형 ({pl:.2f})")

        if self.flags.get("opposite_leg_straight") is False:
            ok_angle = self.feats.get("opposite_knee_bend", 0)
            msgs.append(f"반대 다리 구부림 ({ok_angle:.0f}°)")

        if self.flags.get("heel_grounded") is False:
            hl = self.feats.get("heel_lift", 0)
            msgs.append(f"뒤꿈치 들림 ({hl:.3f})")

        self.feedback_msgs = msgs


# =============================
# 화면 오버레이
# =============================
def draw_overlay(frame, tracker: SideLungeTracker):
    """프레임에 피드백 정보를 오버레이."""
    h, w = frame.shape[:2]

    # 반투명 배경 패널 (좌측 상단)
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (380, 260), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)

    y = 30
    # Rep 카운트 (완전 rep + half rep 표시)
    cv2.putText(frame, f"REPS: {tracker.rep_count}",
                (10, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)

    # Half rep 상태 표시
    half_status = ""
    if tracker.right_done and not tracker.left_done:
        half_status = "[R done]"
    elif tracker.left_done and not tracker.right_done:
        half_status = "[L done]"
    elif tracker.in_right:
        half_status = "[R...]"
    elif tracker.in_left:
        half_status = "[L...]"
    cv2.putText(frame, half_status,
                (180, y), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 0), 2)
    y += 35

    # Phase + 방향
    phase_color = {
        "START": (0, 255, 0),
        "DESCENT": (100, 200, 255),
        "BOTTOM": (0, 165, 255),
        "ASCENT": (255, 200, 100),
        "MID": (200, 200, 200),
        "UNKNOWN": (128, 128, 128),
    }
    cv2.putText(frame, f"{tracker.phase}",
                (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                phase_color.get(tracker.phase, (255, 255, 255)), 2)

    # 방향 표시 (색상으로 구분)
    dir_color = {"LEFT": (255, 100, 100), "RIGHT": (100, 100, 255), "NONE": (200, 200, 200)}
    cv2.putText(frame, f"[{tracker.direction}]",
                (140, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                dir_color.get(tracker.direction, (200, 200, 200)), 2)
    y += 28

    # 양쪽 무릎 각도
    r_str = f"{tracker.r_knee:.0f}" if tracker.r_knee and not math.isnan(tracker.r_knee) else "---"
    l_str = f"{tracker.l_knee:.0f}" if tracker.l_knee and not math.isnan(tracker.l_knee) else "---"
    cv2.putText(frame, f"R:{r_str} / L:{l_str}",
                (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (200, 200, 200), 2)
    y += 30

    # 품질 체크 (아이콘식)
    checks = [
        ("상체", tracker.flags.get("torso_upright")),
        ("무릎", tracker.flags.get("knee_safe")),
        ("골반", tracker.flags.get("pelvis_stable")),
        ("반대다리", tracker.flags.get("opposite_leg_straight")),
        ("뒤꿈치", tracker.flags.get("heel_grounded")),
    ]
    for label, ok in checks:
        if ok is None:
            mark, color = "-", (128, 128, 128)
        elif ok:
            mark, color = "OK", (0, 255, 0)
        else:
            mark, color = "NG", (0, 0, 255)
        cv2.putText(frame, f"{label}: {mark}",
                    (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
        y += 22

    # 경고 메시지 (우측 상단)
    if tracker.feedback_msgs:
        for i, msg in enumerate(tracker.feedback_msgs):
            msg_y = 40 + i * 35
            text_size = cv2.getTextSize(msg, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)[0]
            msg_x = w - text_size[0] - 20
            cv2.rectangle(frame, (msg_x - 10, msg_y - 25),
                          (w, msg_y + 5), (0, 0, 180), -1)
            cv2.putText(frame, msg, (msg_x, msg_y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

    # 무릎 각도 게이지 바 (하단)
    if tracker.knee_angle_m is not None and not math.isnan(tracker.knee_angle_m):
        bar_x, bar_y = 10, h - 40
        bar_w = w - 20
        bar_h = 20

        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h),
                      (60, 60, 60), -1)

        # 각도 범위: 60° ~ 180°
        ratio = max(0.0, min(1.0, (tracker.knee_angle_m - 60) / 120.0))
        fill_w = int(bar_w * ratio)

        if tracker.phase == "BOTTOM":
            bar_color = (0, 165, 255)
        elif tracker.phase == "START":
            bar_color = (0, 255, 0)
        else:
            bar_color = (200, 200, 200)

        cv2.rectangle(frame, (bar_x, bar_y),
                      (bar_x + fill_w, bar_y + bar_h), bar_color, -1)

        # 임계선 표시
        start_x = bar_x + int(bar_w * (STANDING_THRESH - 60) / 120)
        bottom_x = bar_x + int(bar_w * (BOTTOM_THRESH - 60) / 120)
        cv2.line(frame, (start_x, bar_y), (start_x, bar_y + bar_h), (0, 200, 0), 2)
        cv2.line(frame, (bottom_x, bar_y), (bottom_x, bar_y + bar_h), (0, 120, 255), 2)

        # 라벨
        cv2.putText(frame, "BOTTOM", (bottom_x - 30, bar_y - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 120, 255), 1)
        cv2.putText(frame, "START", (start_x - 20, bar_y - 5),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (0, 200, 0), 1)

    return frame


# =============================
# 메인 루프
# =============================
def run(source=0):
    """실시간 피드백 루프.

    Args:
        source: 카메라 인덱스(int) 또는 영상 파일 경로(str)
    """
    mp_drawing = mp.solutions.drawing_utils
    mp_pose_module = mp.solutions.pose

    # 카메라/영상 열기
    if isinstance(source, str) and os.path.isfile(source):
        cap = cv2.VideoCapture(source)
        is_video = True
    else:
        cap = cv2.VideoCapture(int(source))
        is_video = False

    if not cap.isOpened():
        print(f"[ERROR] 소스를 열 수 없습니다: {source}")
        return

    pose = mp_pose_module.Pose(
        static_image_mode=False,
        model_complexity=1,
        min_detection_confidence=0.5,
    )

    tracker = SideLungeTracker()

    print("=== 실시간 사이드 런지 피드백 ===")
    print("  q: 종료")
    print("  r: rep 카운터 리셋")

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            if is_video:
                break
            continue

        # 웹캠 좌우반전 (거울 모드)
        if not is_video:
            frame = cv2.flip(frame, 1)

        img_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = pose.process(img_rgb)

        if results.pose_landmarks:
            # MediaPipe 33관절 [x,y,z] 추출
            landmarks = []
            for lmk in results.pose_landmarks.landmark:
                landmarks.append([lmk.x, lmk.y, lmk.z])

            # 실시간 분석
            tracker.update(landmarks)

            # 스켈레톤 그리기
            mp_drawing.draw_landmarks(
                frame, results.pose_landmarks, mp_pose_module.POSE_CONNECTIONS,
                mp_drawing.DrawingSpec(color=(245, 117, 66), thickness=2, circle_radius=2),
                mp_drawing.DrawingSpec(color=(245, 66, 230), thickness=2),
            )

        # 오버레이 그리기
        frame = draw_overlay(frame, tracker)

        cv2.imshow("Side Lunge Feedback", frame)

        key = cv2.waitKey(1 if not is_video else 30) & 0xFF
        if key == ord('q'):
            break
        elif key == ord('r'):
            tracker.reset()
            print("[RESET] Rep counter reset.")

    pose.close()
    cap.release()
    cv2.destroyAllWindows()
    print(f"[DONE] 총 {tracker.rep_count} reps 완료.")


if __name__ == "__main__":
    src = sys.argv[1] if len(sys.argv) > 1 else 0
    # 숫자면 카메라 인덱스, 아니면 파일 경로
    if isinstance(src, str) and src.isdigit():
        src = int(src)
    run(source=src)
