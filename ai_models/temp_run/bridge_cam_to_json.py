"""
웹캠 → MediaPipe 3D → 실시간 바이셉컬 피드백

웹캠에서 MediaPipe Pose로 3D 관절 좌표를 추출하고,
label_curl_3d.py의 분석 함수를 매 프레임 호출하여
실시간으로 화면에 피드백을 표시합니다.

Usage:
    python bridge_cam_to_json.py            # 웹캠 (기본 카메라, 좌우반전)
    python bridge_cam_to_json.py 1          # 카메라 인덱스 1
    python bridge_cam_to_json.py video.mp4  # 영상 파일 (반전 없음)

조작:
    q : 종료
    r : rep 카운터 리셋
"""

import sys
import os

import cv2
import mediapipe as mp
import numpy as np

# label_curl_3d 분석 함수 임포트
sys.path.insert(0, os.path.dirname(__file__))
from label_curl_3d import (
    normalize_pts, angle_3d, classify_phase,
    compute_features, compute_flags,
    EXTENDED_THRESH, CURLED_THRESH,
)


# =============================
# MediaPipe → label_curl_3d.py 관절 매핑
# =============================
MP_TO_CURL_MAP = {
    0:  "Nose",
    2:  "Left Eye",
    5:  "Right Eye",
    7:  "Left Ear",
    8:  "Right Ear",
    11: "Left Shoulder",
    12: "Right Shoulder",
    13: "Left Elbow",
    14: "Right Elbow",
    15: "Left Wrist",
    16: "Right Wrist",
    19: "Left Palm",
    20: "Right Palm",
    23: "Left Hip",
    24: "Right Hip",
    25: "Left Knee",
    26: "Right Knee",
    27: "Left Ankle",
    28: "Right Ankle",
    31: "Left Foot",
    32: "Right Foot",
}

INTERPOLATED = {
    "Neck":  (11, 12),
    "Waist": (23, 24),
}

# 좌표 변환 스케일
BODY_SCALE = 180.0
Z_SCALE    = 100.0
Z_OFFSET   = -35.0


def _to_scaled(x, y, z):
    return {
        "x": (0.5 - x) * BODY_SCALE,
        "y": (1.0 - y) * BODY_SCALE,
        "z": z * Z_SCALE + Z_OFFSET,
    }


def landmarks_to_pts(landmarks):
    """MediaPipe 33관절 [x,y,z] → label_curl_3d.py pts 딕셔너리."""
    pts = {}

    for mp_idx, name in MP_TO_CURL_MAP.items():
        lm = landmarks[mp_idx]
        pts[name] = _to_scaled(lm[0], lm[1], lm[2])

    for name, (i1, i2) in INTERPOLATED.items():
        a, b = landmarks[i1], landmarks[i2]
        pts[name] = _to_scaled(
            (a[0]+b[0])/2, (a[1]+b[1])/2, (a[2]+b[2])/2
        )

    # Back = midpoint(Neck, Waist)
    n, w = pts["Neck"], pts["Waist"]
    pts["Back"] = {
        "x": (n["x"]+w["x"])/2,
        "y": (n["y"]+w["y"])/2,
        "z": (n["z"]+w["z"])/2,
    }

    return pts


# =============================
# 실시간 상태 추적
# =============================
class CurlTracker:
    """실시간 바이셉컬 rep 카운팅 + 피드백 상태."""

    # 피드백 임계값 (label_curl_3d.py와 동기화)
    ELBOW_DRIFT_THRESHOLD = 50.0

    def __init__(self, side="R"):
        self.side = side
        self.rep_count = 0
        self.seen_curl = False
        self.started = False
        self.ref_pts = None      # 기준 자세 (첫 EXT 프레임)
        self.phase = "unknown"
        self.prev_phase = "unknown"
        self.angle = None
        self.feats = {}
        self.flags = {}
        self.feedback_msgs = []

        # rep별 최대값 추적
        self.rep_max_elbow_drift = 0.0

        # 대기 중인 피드백 (다음 rep 시작 시 표시)
        self.pending_feedback = []

    def reset(self):
        self.__init__(self.side)

    def update(self, landmarks):
        """한 프레임 처리 → 피드백 갱신."""
        raw_pts = landmarks_to_pts(landmarks)
        pts = normalize_pts(raw_pts)

        S = self.side + "Shoulder"
        E = self.side + "Elbow"
        W = self.side + "Wrist"

        # 1) 엘보우 각도
        if S in pts and E in pts and W in pts:
            self.angle = angle_3d(pts[S], pts[E], pts[W])
        else:
            self.angle = None

        # 2) phase 분류
        self.prev_phase = self.phase
        self.phase = classify_phase(self.angle)

        # 3) rep 카운팅
        if not self.started and self.phase == "EXT":
            self.started = True
            self.ref_pts = pts  # 기준 자세 저장

        rep_completed = False
        rep_started = False
        if self.started:
            # CURL 진입 감지 (다음 rep 시작)
            if self.phase == "CURL" and self.prev_phase != "CURL":
                rep_started = True
                self.seen_curl = True
            elif self.phase == "CURL":
                self.seen_curl = True
            elif self.phase == "EXT" and self.seen_curl:
                self.rep_count += 1
                self.seen_curl = False
                rep_completed = True

        # 4) 기준 자세가 없으면 현재 프레임 사용
        if self.ref_pts is None:
            self.ref_pts = pts

        # 5) features & flags
        self.feats = compute_features(pts, self.ref_pts, side=self.side)
        self.flags = compute_flags(self.feats, self.phase)

        # 6) rep 동안 최대값 추적
        drift = self.feats.get("elbow_drift") or 0
        self.rep_max_elbow_drift = max(self.rep_max_elbow_drift, drift)

        # 7) 다음 rep 시작 시 대기 중인 피드백 표시
        if rep_started and self.pending_feedback:
            self.feedback_msgs = self.pending_feedback
            self.pending_feedback = []

        # 8) rep 완료 시: 피드백 숨기고, 현재 rep 피드백을 대기열에 저장
        if rep_completed:
            self.feedback_msgs = []  # 현재 피드백 숨기기
            self._save_pending_feedback()
            # 다음 rep을 위해 최대값 초기화
            self.rep_max_elbow_drift = 0.0

    def _save_pending_feedback(self):
        """rep 완료 시 피드백을 대기열에 저장 (다음 rep 시작 시 표시)."""
        msgs = []

        if self.rep_max_elbow_drift > self.ELBOW_DRIFT_THRESHOLD:
            msgs.append("Elbow: Fix to side")

        self.pending_feedback = msgs


# =============================
# 화면 오버레이
# =============================
def draw_overlay(frame, tracker: CurlTracker):
    """프레임에 피드백 정보를 오버레이."""
    h, w = frame.shape[:2]

    # 반투명 배경 패널 (좌측 상단) - 2개 항목으로 축소
    overlay = frame.copy()
    cv2.rectangle(overlay, (0, 0), (340, 130), (0, 0, 0), -1)
    cv2.addWeighted(overlay, 0.6, frame, 0.4, 0, frame)

    y = 30
    # Rep 카운트
    cv2.putText(frame, f"REPS: {tracker.rep_count}",
                (10, y), cv2.FONT_HERSHEY_SIMPLEX, 1.0, (0, 255, 255), 2)
    y += 35

    # Phase + 각도
    phase_color = {
        "EXT": (0, 255, 0),
        "CURL": (0, 165, 255),
        "MID": (200, 200, 200),
        "unknown": (128, 128, 128),
    }
    angle_str = f"{tracker.angle:.0f}" if tracker.angle is not None else "---"
    cv2.putText(frame, f"{tracker.phase}  {angle_str}deg",
                (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.7,
                phase_color.get(tracker.phase, (255,255,255)), 2)
    y += 30

    # 품질 체크 (아이콘식) - 1가지만 유지
    checks = [
        ("Elbow", tracker.flags.get("elbow_fixed")),
    ]
    for label, ok in checks:
        if ok is None:
            mark, color = "-", (128, 128, 128)
        elif ok:
            mark, color = "OK", (0, 255, 0)
        else:
            mark, color = "NG", (0, 0, 255)
        cv2.putText(frame, f"{label}: {mark}",
                    (10, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 2)
        y += 25

    # 경고 메시지 (우측 상단)
    if tracker.feedback_msgs:
        for i, msg in enumerate(tracker.feedback_msgs):
            msg_y = 40 + i * 35
            # 배경
            text_size = cv2.getTextSize(msg, cv2.FONT_HERSHEY_SIMPLEX, 0.7, 2)[0]
            msg_x = w - text_size[0] - 20
            cv2.rectangle(frame, (msg_x - 10, msg_y - 25),
                          (w, msg_y + 5), (0, 0, 180), -1)
            cv2.putText(frame, msg, (msg_x, msg_y),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)

    # 각도 게이지 바 (하단)
    if tracker.angle is not None:
        bar_x, bar_y = 10, h - 40
        bar_w = w - 20
        bar_h = 20

        cv2.rectangle(frame, (bar_x, bar_y), (bar_x + bar_w, bar_y + bar_h),
                       (60, 60, 60), -1)

        ratio = max(0.0, min(1.0, tracker.angle / 180.0))
        fill_w = int(bar_w * ratio)

        if tracker.phase == "CURL":
            bar_color = (0, 165, 255)
        elif tracker.phase == "EXT":
            bar_color = (0, 255, 0)
        else:
            bar_color = (200, 200, 200)

        cv2.rectangle(frame, (bar_x, bar_y),
                       (bar_x + fill_w, bar_y + bar_h), bar_color, -1)

        # 임계선 표시
        ext_x = bar_x + int(bar_w * EXTENDED_THRESH / 180)
        curl_x = bar_x + int(bar_w * CURLED_THRESH / 180)
        cv2.line(frame, (ext_x, bar_y), (ext_x, bar_y + bar_h), (0, 200, 0), 2)
        cv2.line(frame, (curl_x, bar_y), (curl_x, bar_y + bar_h), (0, 120, 255), 2)

    return frame


# =============================
# 메인 루프
# =============================
def run(source=0, side="Left"):  # 미러링: 사용자 오른팔 = 카메라 Left
    """실시간 피드백 루프.

    Args:
        source: 카메라 인덱스(int) 또는 영상 파일 경로(str)
        side: "Right" 또는 "Left"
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

    prefix = "R" if side == "Right" else "L"
    tracker = CurlTracker(side=prefix)

    print("=== 실시간 바이셉컬 피드백 ===")
    print(f"  분석 팔: {side}")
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
                mp_drawing.DrawingSpec(color=(245,117,66), thickness=2, circle_radius=2),
                mp_drawing.DrawingSpec(color=(245,66,230), thickness=2),
            )

        # 오버레이 그리기
        frame = draw_overlay(frame, tracker)

        cv2.imshow("Bicep Curl Feedback", frame)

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
