"""
Side Lunge 3D 자세 분석 파이프라인
- 데이터: MIADatasetOfficial/train/Subject*/SideLunges/*/joints3d.npy
- 관절: VIBE 49-joint (OpenPose + SMPL + H36M)
- Phase: START → DESCENT → BOTTOM → ASCENT (각 방향별)
- Rep: RIGHT 1회 + LEFT 1회 = 1 rep
"""

import numpy as np
import math
import csv
import os
from dataclasses import dataclass, field
from typing import Dict, Tuple, Optional, List

# =============================
# 0) 설정
# =============================

# --- VIBE 49-joint OpenPose indices (joints3d.npy 기준) ---
class J:
    """OpenPose joint indices in VIBE output"""
    NOSE        = 0
    NECK        = 1
    R_SHOULDER  = 2
    R_ELBOW     = 3
    R_WRIST     = 4
    L_SHOULDER  = 5
    L_ELBOW     = 6
    L_WRIST     = 7
    MID_HIP     = 8
    R_HIP       = 9
    R_KNEE      = 10
    R_ANKLE     = 11
    L_HIP       = 12
    L_KNEE      = 13
    L_ANKLE     = 14
    R_EYE       = 15
    L_EYE       = 16
    R_EAR       = 17
    L_EAR       = 18
    L_BIG_TOE   = 19
    L_SMALL_TOE = 20
    L_HEEL      = 21
    R_BIG_TOE   = 22
    R_SMALL_TOE = 23
    R_HEEL      = 24
    # H36M/MPII extra joints
    PELVIS_MPII = 39
    THORAX_MPII = 40
    SPINE_H36M  = 41
    HEAD_H36M   = 43

# --- 좌표계: Y는 negative=UP, positive=DOWN ---

# --- Phase 임계값 (무릎 각도 기준) ---
STANDING_THRESH  = 145.0   # 이 이상이면 서있는 상태 (START) - 양쪽 다 충족해야
BOTTOM_THRESH    = 120.0   # 이 이하이면 최저점 (BOTTOM)
DESCENT_ASCENT_THRESH = 5.0  # 각도 변화량 임계값 (하강/상승 구분용)

# --- 품질 피드백 임계값 ---
# 데이터 기반 캘리브레이션 (MIADatasetOfficial 1,299 samples 분석):
# forward_lean: standing mean=0.18, lunge mean=0.64 → 과도한 기울임 = p90 of lunge = 0.82
FORWARD_LEAN_MAX     = 0.75   # 상체 전방 기울임 최대 (수직 대비 수평 비율)
KNEE_OVER_TOE_MAX    = 0.10   # 무릎이 발끝 넘어간 거리 (normalized units)
# pelvis_level: standing mean=0.06, lunge mean=0.14 → 과도 = p90 of lunge = 0.20
PELVIS_LEVEL_MAX     = 0.20   # 골반 수평 유지 (L/R hip y 차이 / hip 너비)
OPPOSITE_KNEE_BEND   = 145.0  # 반대쪽 다리 최소 각도 (이하면 구부러짐)
HEEL_LIFT_MAX        = 0.03   # 발꿈치-발바닥 Y차이 (normalized units)

# --- ROM 임계값 ---
ROM_BOTTOM_BAD = 120.0   # 최저점 각도가 이보다 크면 가동범위 부족


# =============================
# 1) 기하 유틸 (3D, numpy)
# =============================
Vec3 = np.ndarray  # shape (3,)

def angle_3d(a: Vec3, b: Vec3, c: Vec3) -> float:
    """∠ABC (b가 꼭지점), 3D 벡터 내적"""
    ba = a - b
    bc = c - b
    na = np.linalg.norm(ba)
    nc = np.linalg.norm(bc)
    if na < 1e-6 or nc < 1e-6:
        return float('nan')
    dot = np.dot(ba, bc)
    cosv = np.clip(dot / (na * nc), -1.0, 1.0)
    return float(np.degrees(np.arccos(cosv)))


def dist3(p: Vec3, q: Vec3) -> float:
    return float(np.linalg.norm(p - q))


def com_from_joints(frame: np.ndarray) -> Vec3:
    """
    간이 Center of Mass 추정.
    주요 관절 가중 평균 (머리, 몸통, 팔, 다리)
    """
    # 간이 COM: pelvis(MPII)=40%, neck=10%, 양쪽hip=15%씩, 양쪽knee=10%씩
    weights = {
        J.PELVIS_MPII: 0.40,
        J.NECK: 0.10,
        J.R_HIP: 0.15,
        J.L_HIP: 0.15,
        J.R_KNEE: 0.10,
        J.L_KNEE: 0.10,
    }
    com = np.zeros(3)
    for idx, w in weights.items():
        com += frame[idx] * w
    return com


# =============================
# 2) Phase 분류
# =============================
def get_knee_angles(frame: np.ndarray) -> Tuple[float, float]:
    """양쪽 무릎 각도 계산. Returns (right_knee, left_knee)"""
    r_knee = angle_3d(frame[J.R_HIP], frame[J.R_KNEE], frame[J.R_ANKLE])
    l_knee = angle_3d(frame[J.L_HIP], frame[J.L_KNEE], frame[J.L_ANKLE])
    return r_knee, l_knee


def detect_lunge_direction(frame: np.ndarray) -> str:
    """
    어느 쪽으로 런지하는지 감지.
    무릎 각도가 더 작은 쪽이 런지 방향.
    양쪽 다 비슷하면 NONE (START 자세).
    """
    r_knee, l_knee = get_knee_angles(frame)

    if math.isnan(r_knee) or math.isnan(l_knee):
        return "UNKNOWN"

    diff = r_knee - l_knee
    if abs(diff) < 5.0:
        return "NONE"
    elif l_knee < r_knee:
        return "LEFT"
    else:
        return "RIGHT"


def classify_phase_simple(r_knee: float, l_knee: float) -> Tuple[str, str]:
    """
    단일 프레임 기반 Phase + Direction 분류.
    Returns: (phase, direction)

    Phase:
    - START: 양쪽 무릎 모두 편 상태 (standing)
    - BOTTOM: 이동 측 무릎이 깊이 구부러진 상태
    - MID: START와 BOTTOM 사이 (temporal context 없이 DESCENT/ASCENT 구분 불가)

    Direction:
    - NONE: 양쪽 비슷 (START)
    - LEFT: 왼쪽으로 런지
    - RIGHT: 오른쪽으로 런지
    """
    if math.isnan(r_knee) or math.isnan(l_knee):
        return "UNKNOWN", "UNKNOWN"

    # 양쪽 모두 펴있으면 START
    if r_knee >= STANDING_THRESH and l_knee >= STANDING_THRESH:
        return "START", "NONE"

    # 방향 결정: 더 구부러진 쪽
    if l_knee < r_knee:
        direction = "LEFT"
        moving_angle = l_knee
    else:
        direction = "RIGHT"
        moving_angle = r_knee

    # Phase 결정
    if moving_angle <= BOTTOM_THRESH:
        return "BOTTOM", direction
    else:
        return "MID", direction


def classify_phase_with_context(
    r_knee: float,
    l_knee: float,
    prev_phase: str,
    prev_direction: str,
    prev_angle: Optional[float],
) -> Tuple[str, str]:
    """
    Temporal context를 활용한 Phase 분류.
    DESCENT vs ASCENT 구분 가능.

    Returns: (phase, direction)

    Phase flow:
    START → DESCENT → BOTTOM → ASCENT → START
    """
    if math.isnan(r_knee) or math.isnan(l_knee):
        return "UNKNOWN", "UNKNOWN"

    # 양쪽 모두 펴있으면 START
    if r_knee >= STANDING_THRESH and l_knee >= STANDING_THRESH:
        return "START", "NONE"

    # 방향 결정: 더 구부러진 쪽
    if l_knee < r_knee:
        direction = "LEFT"
        moving_angle = l_knee
    else:
        direction = "RIGHT"
        moving_angle = r_knee

    # BOTTOM 판정
    if moving_angle <= BOTTOM_THRESH:
        return "BOTTOM", direction

    # MID 영역: DESCENT vs ASCENT 구분
    if prev_phase == "START" or prev_phase == "DESCENT":
        # START나 DESCENT에서 왔으면 → DESCENT (내려가는 중)
        return "DESCENT", direction
    elif prev_phase == "BOTTOM" or prev_phase == "ASCENT":
        # BOTTOM이나 ASCENT에서 왔으면 → ASCENT (올라가는 중)
        return "ASCENT", direction
    else:
        # 이전 정보가 없거나 UNKNOWN → 각도 변화로 판단
        if prev_angle is not None and not math.isnan(prev_angle):
            if moving_angle < prev_angle - DESCENT_ASCENT_THRESH:
                return "DESCENT", direction
            elif moving_angle > prev_angle + DESCENT_ASCENT_THRESH:
                return "ASCENT", direction
        # 기본값: MID
        return "MID", direction


# Legacy compatibility
def classify_phase(knee_angle_moving: float, knee_angle_opposite: float) -> str:
    """Legacy: 단순 Phase 분류 (backward compatibility)"""
    if math.isnan(knee_angle_moving):
        return "UNKNOWN"

    if knee_angle_moving >= STANDING_THRESH and knee_angle_opposite >= STANDING_THRESH:
        return "START"
    elif knee_angle_moving <= BOTTOM_THRESH:
        return "BOTTOM"
    else:
        return "MID"


# =============================
# 3) Rep 카운팅
# =============================
# Rep 정의: RIGHT 1회 + LEFT 1회 = 1 rep
# Half-rep: 한쪽만 완료 (RIGHT 또는 LEFT)

def count_reps_new(phases: List[str], directions: List[str]) -> Tuple[List[int], List[int]]:
    """
    새로운 Rep 카운팅 로직.
    RIGHT 1회 + LEFT 1회 = 1 rep

    Args:
        phases: 프레임별 Phase 리스트
        directions: 프레임별 Direction 리스트

    Returns:
        rep_ids: 프레임별 rep_id (0, 1, 2, ...)
        half_rep_ids: 프레임별 half_rep_id (0, 1, 2, ... - 각 방향별 횟수)
    """
    n = len(phases)
    rep_ids = [0] * n
    half_rep_ids = [0] * n

    current_rep = 0
    current_half = 0
    started = False

    # 상태 추적
    right_done = False  # 현재 rep에서 RIGHT 완료 여부
    left_done = False   # 현재 rep에서 LEFT 완료 여부
    in_right = False    # 현재 RIGHT 동작 중
    in_left = False     # 현재 LEFT 동작 중
    seen_right_bottom = False
    seen_left_bottom = False

    for i in range(n):
        ph = phases[i]
        dr = directions[i]

        # 시작 감지
        if not started and ph == "START":
            started = True

        if started:
            # RIGHT 방향 진입
            if dr == "RIGHT" and not in_right:
                in_right = True
                in_left = False
                seen_right_bottom = False

            # LEFT 방향 진입
            if dr == "LEFT" and not in_left:
                in_left = True
                in_right = False
                seen_left_bottom = False

            # BOTTOM 도달
            if ph == "BOTTOM":
                if dr == "RIGHT":
                    seen_right_bottom = True
                elif dr == "LEFT":
                    seen_left_bottom = True

            # START 복귀 = 한쪽 동작 완료
            if ph == "START":
                # RIGHT 완료 체크
                if in_right and seen_right_bottom and not right_done:
                    right_done = True
                    current_half += 1
                    in_right = False
                    seen_right_bottom = False

                # LEFT 완료 체크
                if in_left and seen_left_bottom and not left_done:
                    left_done = True
                    current_half += 1
                    in_left = False
                    seen_left_bottom = False

                # 양쪽 모두 완료 = 1 rep
                if right_done and left_done:
                    current_rep += 1
                    right_done = False
                    left_done = False

        rep_ids[i] = current_rep
        half_rep_ids[i] = current_half

    return rep_ids, half_rep_ids


def count_reps(phases: List[str]) -> List[int]:
    """
    Legacy: 단순 Rep 카운팅 (backward compatibility).
    START → BOTTOM → START = 1 rep (방향 무관)
    """
    rep_ids = [0] * len(phases)
    current_rep = 0
    seen_bottom = False
    started = False

    for i, ph in enumerate(phases):
        if not started and ph == "START":
            started = True

        if started:
            if ph == "BOTTOM":
                seen_bottom = True
            elif ph == "START" and seen_bottom:
                current_rep += 1
                seen_bottom = False

        rep_ids[i] = current_rep

    return rep_ids


# =============================
# 4) 피드백 Feature 계산 (3D)
# =============================
def compute_features(
    frame: np.ndarray,
    ref_frame: np.ndarray,
    direction: str,
) -> Dict[str, Optional[float]]:
    """
    한 프레임의 피드백 특성 추출.

    Args:
        frame: (49, 3) 관절 좌표
        ref_frame: (49, 3) 기준 자세 (첫 START 프레임)
        direction: "LEFT" or "RIGHT" - 런지 방향
    """
    feats: Dict[str, Optional[float]] = {
        "knee_angle_moving": None,     # 이동 측 무릎 각도
        "knee_angle_opposite": None,   # 반대 측 무릎 각도
        "forward_lean": None,          # 상체 전방 기울임
        "knee_over_toe": None,         # 무릎-발끝 초과 거리
        "pelvis_level": None,          # 골반 수평 차이
        "weight_shift": None,          # 체중 이동 (COM x 위치)
        "heel_lift": None,             # 지지발 뒤꿈치 들림
        "opposite_knee_bend": None,    # 반대쪽 무릎 구부림
    }

    # 런지 방향에 따른 관절 선택
    if direction == "LEFT":
        hip_m, knee_m, ankle_m = J.L_HIP, J.L_KNEE, J.L_ANKLE
        hip_o, knee_o, ankle_o = J.R_HIP, J.R_KNEE, J.R_ANKLE
        toe_m = J.L_BIG_TOE
        heel_o = J.R_HEEL
    elif direction == "RIGHT":
        hip_m, knee_m, ankle_m = J.R_HIP, J.R_KNEE, J.R_ANKLE
        hip_o, knee_o, ankle_o = J.L_HIP, J.L_KNEE, J.L_ANKLE
        toe_m = J.R_BIG_TOE
        heel_o = J.L_HEEL
    else:
        # NEUTRAL/UNKNOWN: 양쪽 다 측정
        hip_m, knee_m, ankle_m = J.L_HIP, J.L_KNEE, J.L_ANKLE
        hip_o, knee_o, ankle_o = J.R_HIP, J.R_KNEE, J.R_ANKLE
        toe_m = J.L_BIG_TOE
        heel_o = J.R_HEEL

    # (1) 무릎 각도 - 이동 측
    feats["knee_angle_moving"] = angle_3d(
        frame[hip_m], frame[knee_m], frame[ankle_m]
    )

    # (2) 무릎 각도 - 반대 측
    feats["knee_angle_opposite"] = angle_3d(
        frame[hip_o], frame[knee_o], frame[ankle_o]
    )

    # (3) 상체 전방 기울임 (Neck→MidHip 벡터의 수평/수직 비율)
    neck = frame[J.NECK]
    midhip = frame[J.MID_HIP]
    spine_vec = neck - midhip  # neck은 y가 더 negative (위쪽)
    spine_len = np.linalg.norm(spine_vec)
    if spine_len > 1e-6:
        # Y는 아래가 positive → spine_vec[1]는 negative
        # horizontal = sqrt(x^2 + z^2)
        horizontal = math.sqrt(spine_vec[0]**2 + spine_vec[2]**2)
        feats["forward_lean"] = horizontal / spine_len

    # (4) 무릎이 발끝 넘어가는지 (이동 측)
    # X-Z 평면에서 무릎과 발끝의 전후 관계
    knee_pos = frame[knee_m]
    toe_pos = frame[toe_m]
    ankle_pos = frame[ankle_m]
    # 발 방향 기준: ankle → toe 방향에서 knee가 toe 앞에 있으면 오류
    foot_dir = toe_pos - ankle_pos
    foot_len = np.linalg.norm(foot_dir[[0, 2]])  # XZ 평면
    if foot_len > 1e-6:
        knee_to_toe = knee_pos - toe_pos
        # foot_dir 방향으로의 투영 (양수면 발끝 넘어감)
        proj = np.dot(knee_to_toe[[0, 2]], foot_dir[[0, 2]]) / foot_len
        feats["knee_over_toe"] = float(proj)

    # (5) 골반 수평 유지 (L_Hip vs R_Hip의 Y 차이, 전체 허리 길이 대비)
    l_hip_y = frame[J.L_HIP][1]
    r_hip_y = frame[J.R_HIP][1]
    hip_width = dist3(frame[J.L_HIP], frame[J.R_HIP])
    if hip_width > 1e-6:
        feats["pelvis_level"] = abs(l_hip_y - r_hip_y) / hip_width

    # (6) 체중 이동 (COM의 X 위치 vs 이동 측 발의 X 위치)
    com = com_from_joints(frame)
    moving_foot_x = frame[ankle_m][0]
    ref_com = com_from_joints(ref_frame)
    # COM이 이동 측 발 쪽으로 얼마나 이동했는지
    feats["weight_shift"] = float(com[0] - ref_com[0])

    # (7) 지지발 뒤꿈치 들림
    # heel vs ankle의 Y 관계 변화로 측정 (절대 위치가 아닌 상대 위치)
    heel_y = frame[heel_o][1]
    ankle_o_y = frame[ankle_o][1]
    heel_ref_y = ref_frame[heel_o][1]
    ankle_ref_y = ref_frame[ankle_o][1]
    # 기준: heel은 ankle보다 Y가 크거나 같음 (아래에 있음)
    # 들림: heel-ankle 차이가 줄어듦
    ref_gap = heel_ref_y - ankle_ref_y  # 기준 gap (positive = heel이 아래)
    cur_gap = heel_y - ankle_o_y
    feats["heel_lift"] = float(ref_gap - cur_gap)  # positive = 들림

    # (8) 반대쪽 무릎 구부림
    feats["opposite_knee_bend"] = feats["knee_angle_opposite"]

    return feats


def compute_flags(feats: Dict[str, Optional[float]], phase: str) -> Dict[str, Optional[bool]]:
    """Phase별 피드백 플래그 계산"""
    flags: Dict[str, Optional[bool]] = {
        "torso_upright": None,        # 상체 수직 유지
        "knee_safe": None,            # 무릎-발끝 정렬
        "pelvis_stable": None,        # 골반 수평
        "opposite_leg_straight": None, # 반대쪽 다리 편 상태
        "heel_grounded": None,        # 뒤꿈치 접지
    }

    if feats["forward_lean"] is not None:
        flags["torso_upright"] = (feats["forward_lean"] <= FORWARD_LEAN_MAX)

    if feats["knee_over_toe"] is not None:
        flags["knee_safe"] = (feats["knee_over_toe"] <= KNEE_OVER_TOE_MAX)

    if feats["pelvis_level"] is not None:
        flags["pelvis_stable"] = (feats["pelvis_level"] <= PELVIS_LEVEL_MAX)

    if feats["opposite_knee_bend"] is not None:
        flags["opposite_leg_straight"] = (feats["opposite_knee_bend"] >= OPPOSITE_KNEE_BEND)

    if feats["heel_lift"] is not None:
        flags["heel_grounded"] = (feats["heel_lift"] <= HEEL_LIFT_MAX)

    return flags


# =============================
# 5) Rep 요약
# =============================
@dataclass
class RepSummary:
    rep_id: int
    direction: str = "UNKNOWN"
    frames: List[int] = field(default_factory=list)
    min_knee_angle: Optional[float] = None
    max_knee_angle: Optional[float] = None
    forward_lean_max: Optional[float] = None
    knee_over_toe_max: Optional[float] = None
    pelvis_level_max: Optional[float] = None
    heel_lift_max: Optional[float] = None
    opposite_knee_bend_min: Optional[float] = None
    rom_ok: Optional[bool] = None


def _upd_max(cur, val):
    if val is None or math.isnan(val) if isinstance(val, float) else val is None:
        return cur
    if cur is None:
        return val
    return max(cur, val)


def _upd_min(cur, val):
    if val is None or (isinstance(val, float) and math.isnan(val)):
        return cur
    if cur is None:
        return val
    return min(cur, val)


def build_rep_summaries(
    rep_ids: List[int],
    knee_angles: List[float],
    all_feats: List[Dict],
    directions: List[str],
) -> Dict[int, RepSummary]:
    rep_map: Dict[int, RepSummary] = {}

    for i, rid in enumerate(rep_ids):
        if rid == 0:
            continue
        if rid not in rep_map:
            rep_map[rid] = RepSummary(rep_id=rid)
        r = rep_map[rid]
        r.frames.append(i)

        ang = knee_angles[i]
        if not math.isnan(ang):
            r.min_knee_angle = _upd_min(r.min_knee_angle, ang)
            r.max_knee_angle = _upd_max(r.max_knee_angle, ang)

        fe = all_feats[i]
        r.forward_lean_max = _upd_max(r.forward_lean_max, fe.get("forward_lean"))
        r.knee_over_toe_max = _upd_max(r.knee_over_toe_max, fe.get("knee_over_toe"))
        r.pelvis_level_max = _upd_max(r.pelvis_level_max, fe.get("pelvis_level"))
        r.heel_lift_max = _upd_max(r.heel_lift_max, fe.get("heel_lift"))
        r.opposite_knee_bend_min = _upd_min(r.opposite_knee_bend_min, fe.get("opposite_knee_bend"))

        # 가장 많이 나타난 방향을 rep 방향으로
        if directions[i] not in ("NEUTRAL", "UNKNOWN"):
            r.direction = directions[i]

    # ROM 판정
    for r in rep_map.values():
        if r.min_knee_angle is not None:
            r.rom_ok = (r.min_knee_angle <= ROM_BOTTOM_BAD)

    return rep_map


# =============================
# 6) 데이터 로딩
# =============================
def load_subject_sequence(subject_path: str) -> np.ndarray:
    """
    한 Subject의 SideLunges 폴더에서 전체 시퀀스를 로드.
    각 frame folder의 joints3d.npy에서 center frame (index 15)을 추출.

    Returns:
        sequence: (N, 49, 3) where N = number of frame folders
    """
    frame_dirs = sorted(
        [d for d in os.listdir(subject_path) if d.isdigit()],
        key=int
    )

    frames = []
    for fdir in frame_dirs:
        j3d_path = os.path.join(subject_path, fdir, "joints3d.npy")
        if not os.path.exists(j3d_path):
            continue
        j3d = np.load(j3d_path)  # (30, 49, 3)
        # Center frame
        center = j3d[j3d.shape[0] // 2]  # (49, 3)
        frames.append(center)

    return np.array(frames)  # (N, 49, 3)


def load_single_npy(npy_path: str, frame_idx: int = 15) -> np.ndarray:
    """
    단일 joints3d.npy 파일에서 특정 프레임 추출.

    Returns:
        frame: (49, 3)
    """
    j3d = np.load(npy_path)  # (30, 49, 3)
    return j3d[frame_idx]


# =============================
# 7) 메인 분석
# =============================
def analyze_sequence(
    sequence: np.ndarray,
    frame_ids: Optional[List[str]] = None,
) -> Tuple[List[Dict], List[Dict], Dict[int, RepSummary]]:
    """
    전체 시퀀스를 분석.

    Args:
        sequence: (N, 49, 3) 관절 좌표 시퀀스
        frame_ids: 프레임 식별자 리스트 (optional)

    Returns:
        frame_rows: 프레임별 결과 리스트
        rep_rows: rep별 요약 리스트
        rep_map: rep 요약 dict
    """
    N = sequence.shape[0]
    if frame_ids is None:
        frame_ids = [str(i) for i in range(N)]

    # 1) 방향 감지 + 무릎 각도 계산
    directions = []
    knee_angles_moving = []
    knee_angles_opposite = []

    for i in range(N):
        d = detect_lunge_direction(sequence[i])
        directions.append(d)

        if d == "LEFT":
            hip_m, knee_m, ankle_m = J.L_HIP, J.L_KNEE, J.L_ANKLE
            hip_o, knee_o, ankle_o = J.R_HIP, J.R_KNEE, J.R_ANKLE
        elif d == "RIGHT":
            hip_m, knee_m, ankle_m = J.R_HIP, J.R_KNEE, J.R_ANKLE
            hip_o, knee_o, ankle_o = J.L_HIP, J.L_KNEE, J.L_ANKLE
        else:
            # NEUTRAL → both legs measured, use left as default
            hip_m, knee_m, ankle_m = J.L_HIP, J.L_KNEE, J.L_ANKLE
            hip_o, knee_o, ankle_o = J.R_HIP, J.R_KNEE, J.R_ANKLE

        ka_m = angle_3d(sequence[i][hip_m], sequence[i][knee_m], sequence[i][ankle_m])
        ka_o = angle_3d(sequence[i][hip_o], sequence[i][knee_o], sequence[i][ankle_o])
        knee_angles_moving.append(ka_m)
        knee_angles_opposite.append(ka_o)

    # 2) Phase 분류
    phases = []
    for i in range(N):
        ph = classify_phase(knee_angles_moving[i], knee_angles_opposite[i])
        phases.append(ph)

    # 3) Rep 카운팅
    rep_ids = count_reps(phases)

    # 4) 기준 자세 (첫 START 프레임)
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "START":
            ref_idx = i
            break
    ref_frame = sequence[ref_idx]

    # 5) 프레임별 features & flags
    all_feats = []
    all_flags = []
    for i in range(N):
        feats = compute_features(sequence[i], ref_frame, directions[i])
        flags = compute_flags(feats, phases[i])
        all_feats.append(feats)
        all_flags.append(flags)

    # 6) Rep 요약
    rep_map = build_rep_summaries(rep_ids, knee_angles_moving, all_feats, directions)

    # 7) Frame rows
    frame_rows = []
    for i in range(N):
        fe = all_feats[i]
        fl = all_flags[i]

        def fmt(v):
            if v is None:
                return ""
            if isinstance(v, float) and math.isnan(v):
                return ""
            return round(v, 4) if isinstance(v, float) else v

        frame_rows.append({
            "frame_id": frame_ids[i],
            "direction": directions[i],
            "knee_angle_moving": fmt(knee_angles_moving[i]),
            "knee_angle_opposite": fmt(knee_angles_opposite[i]),
            "phase": phases[i],
            "rep_id": rep_ids[i],
            "forward_lean": fmt(fe["forward_lean"]),
            "knee_over_toe": fmt(fe["knee_over_toe"]),
            "pelvis_level": fmt(fe["pelvis_level"]),
            "weight_shift": fmt(fe["weight_shift"]),
            "heel_lift": fmt(fe["heel_lift"]),
            "opposite_knee_bend": fmt(fe["opposite_knee_bend"]),
            "torso_upright": "" if fl["torso_upright"] is None else int(fl["torso_upright"]),
            "knee_safe": "" if fl["knee_safe"] is None else int(fl["knee_safe"]),
            "pelvis_stable": "" if fl["pelvis_stable"] is None else int(fl["pelvis_stable"]),
            "opposite_leg_straight": "" if fl["opposite_leg_straight"] is None else int(fl["opposite_leg_straight"]),
            "heel_grounded": "" if fl["heel_grounded"] is None else int(fl["heel_grounded"]),
        })

    # 8) Rep rows
    rep_rows = []
    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        rep_rows.append({
            "rep_id": r.rep_id,
            "direction": r.direction,
            "frame_count": len(r.frames),
            "min_knee_angle": "" if r.min_knee_angle is None else round(r.min_knee_angle, 1),
            "max_knee_angle": "" if r.max_knee_angle is None else round(r.max_knee_angle, 1),
            "forward_lean_max": "" if r.forward_lean_max is None else round(r.forward_lean_max, 4),
            "knee_over_toe_max": "" if r.knee_over_toe_max is None else round(r.knee_over_toe_max, 4),
            "pelvis_level_max": "" if r.pelvis_level_max is None else round(r.pelvis_level_max, 4),
            "heel_lift_max": "" if r.heel_lift_max is None else round(r.heel_lift_max, 4),
            "opposite_knee_bend_min": "" if r.opposite_knee_bend_min is None else round(r.opposite_knee_bend_min, 1),
            "rom_ok": "" if r.rom_ok is None else int(r.rom_ok),
        })

    return frame_rows, rep_rows, rep_map


# =============================
# 8) 메인 실행
# =============================
def main(subject_path: str, out_frame_csv: str, out_rep_csv: str):
    """한 Subject의 SideLunges 시퀀스 분석"""

    # 프레임 디렉토리 목록
    frame_dirs = sorted(
        [d for d in os.listdir(subject_path) if d.isdigit()],
        key=int
    )

    if not frame_dirs:
        raise ValueError(f"No frame directories found in {subject_path}")

    # 시퀀스 로드
    sequence = load_subject_sequence(subject_path)
    print(f"[INFO] Loaded {sequence.shape[0]} frames from {subject_path}")

    # 분석
    frame_rows, rep_rows, rep_map = analyze_sequence(sequence, frame_dirs)

    # Frame CSV 저장
    if frame_rows:
        frame_fields = list(frame_rows[0].keys())
        with open(out_frame_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=frame_fields)
            w.writeheader()
            w.writerows(frame_rows)

    # Rep CSV 저장
    rep_fields = [
        "rep_id", "direction", "frame_count", "min_knee_angle", "max_knee_angle",
        "forward_lean_max", "knee_over_toe_max", "pelvis_level_max",
        "heel_lift_max", "opposite_knee_bend_min", "rom_ok",
    ]
    with open(out_rep_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rep_fields)
        w.writeheader()
        w.writerows(rep_rows)

    print(f"[OK] Frame labels: {out_frame_csv}")
    print(f"[OK] Rep summary : {out_rep_csv}")
    print(f"[INFO] total_frames={len(frame_rows)}, total_reps={len(rep_map)}")

    # 간단한 통계 출력
    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        print(f"  Rep {rid}: dir={r.direction}, "
              f"knee=[{r.min_knee_angle:.0f}-{r.max_knee_angle:.0f}], "
              f"lean={r.forward_lean_max:.3f}" if r.forward_lean_max else "",
              f"rom_ok={r.rom_ok}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python label_side_lunge_3d.py <subject_sidelunges_path> [out_frame_csv] [out_rep_csv]")
        print("Example: python label_side_lunge_3d.py MIADatasetOfficial/train/Subject1/SideLunges")
        sys.exit(1)

    subject_path = sys.argv[1]
    base_name = os.path.basename(os.path.dirname(subject_path)) + "_SideLunge"

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    out_frame = sys.argv[2] if len(sys.argv) >= 3 else os.path.join(out_dir, f"labels_{base_name}_3d.csv")
    out_rep = sys.argv[3] if len(sys.argv) >= 4 else os.path.join(out_dir, f"rep_{base_name}_3d.csv")

    main(subject_path, out_frame, out_rep)
