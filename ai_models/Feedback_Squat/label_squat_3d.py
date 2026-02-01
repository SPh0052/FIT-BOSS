"""
Squat 3D 자세 분석 파이프라인
- 데이터: MIADatasetOfficial/train/Subject*/Squats/*/joints3d.npy
- 관절: VIBE 49-joint (OpenPose + SMPL + H36M)
- Phase: READY -> DOWN -> BOTTOM -> UP -> FINISH
- Rep: BOTTOM 도달 후 FINISH 복귀 = 1 rep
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
READY_THRESH = 160.0       # 이 이상이면 서있는 상태 (READY/FINISH)
BOTTOM_THRESH = 100.0      # 이 이하이면 최저점 (BOTTOM) - 허벅지가 지면과 수평에 가까움
DOWN_UP_THRESH = 140.0     # READY와 BOTTOM 사이 구간 (DOWN/UP)

# --- 품질 피드백 임계값 ---
# 1. 상체 전방 기울임 (수직 대비 수평 비율)
FORWARD_LEAN_MAX = 0.55    # 상체가 너무 앞으로 기울어짐

# 2. 허리 굽힘 (등이 둥글게 말림) - 어깨-힙-무릎 각도
BACK_ROUNDING_MIN = 160.0  # 이 각도 이하면 허리가 꺾임 (등이 굽음)

# 3. 허리 과신전 (허리를 과도하게 젖힘)
BACK_HYPEREXTENSION_MAX = 195.0  # 이 각도 이상이면 허리가 과도하게 젖혀짐

# 4. 엉덩이 과도하게 뒤로 뺌 (hip이 발목 대비 너무 뒤로)
HIP_BACK_MAX = 0.35        # hip-ankle 수평거리 / 다리길이 비율

# 5. 발 들림 (발꿈치 또는 발끝이 지면에서 떨어짐)
HEEL_LIFT_MAX = 0.025      # 발꿈치 들림 임계값
TOE_LIFT_MAX = 0.02        # 발끝 들림 임계값

# 6. 무릎 valgus (무릎이 안쪽으로 모임) - 특히 일어날 때
KNEE_VALGUS_MIN = 0.85     # 무릎 간격 / 발목 간격 비율

# 기타 임계값
KNEE_OVER_TOE_MAX = 0.08   # 무릎이 발끝 넘어감
ASYMMETRY_MAX = 15.0       # 좌우 비대칭 (무릎 각도 차이)
DEPTH_TOO_SHALLOW = 110.0  # 깊이 부족
DEPTH_TOO_DEEP = 70.0      # 너무 깊음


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


def midpoint(p: Vec3, q: Vec3) -> Vec3:
    return (p + q) / 2.0


# =============================
# 2) Phase 분류
# =============================
def get_knee_angles(frame: np.ndarray) -> Tuple[float, float]:
    """양쪽 무릎 각도 계산. Returns (right_knee, left_knee)"""
    r_knee = angle_3d(frame[J.R_HIP], frame[J.R_KNEE], frame[J.R_ANKLE])
    l_knee = angle_3d(frame[J.L_HIP], frame[J.L_KNEE], frame[J.L_ANKLE])
    return r_knee, l_knee


def get_avg_knee_angle(frame: np.ndarray) -> float:
    """양쪽 무릎 각도 평균"""
    r_knee, l_knee = get_knee_angles(frame)
    if math.isnan(r_knee) and math.isnan(l_knee):
        return float('nan')
    if math.isnan(r_knee):
        return l_knee
    if math.isnan(l_knee):
        return r_knee
    return (r_knee + l_knee) / 2.0


def classify_phase_simple(avg_knee_angle: float) -> str:
    """
    단일 프레임 기반 Phase 분류 (temporal context 없이).

    Phase:
    - READY: 서있는 상태 (무릎 거의 펴짐)
    - BOTTOM: 최저점 (무릎 최대 굴곡)
    - MID: READY와 BOTTOM 사이 (DOWN/UP 구분 불가)
    """
    if math.isnan(avg_knee_angle):
        return "UNKNOWN"

    if avg_knee_angle >= READY_THRESH:
        return "READY"
    elif avg_knee_angle <= BOTTOM_THRESH:
        return "BOTTOM"
    else:
        return "MID"


def classify_phase_with_context(
    avg_knee_angle: float,
    prev_phase: str,
    prev_angle: Optional[float],
) -> str:
    """
    Temporal context를 활용한 Phase 분류.
    DOWN vs UP 구분 가능.

    Phase flow:
    READY -> DOWN -> BOTTOM -> UP -> FINISH (-> READY for next rep)
    """
    if math.isnan(avg_knee_angle):
        return "UNKNOWN"

    # 서있는 상태
    if avg_knee_angle >= READY_THRESH:
        # 이전이 UP이었으면 FINISH
        if prev_phase == "UP":
            return "FINISH"
        return "READY"

    # 최저점
    if avg_knee_angle <= BOTTOM_THRESH:
        return "BOTTOM"

    # MID 영역: DOWN vs UP 구분
    if prev_phase in ("READY", "DOWN"):
        return "DOWN"
    elif prev_phase in ("BOTTOM", "UP"):
        return "UP"
    else:
        # 각도 변화로 판단
        if prev_angle is not None and not math.isnan(prev_angle):
            if avg_knee_angle < prev_angle - 3.0:
                return "DOWN"
            elif avg_knee_angle > prev_angle + 3.0:
                return "UP"
        return "MID"


def classify_phase(avg_knee_angle: float) -> str:
    """Legacy: 단순 Phase 분류 (backward compatibility)"""
    return classify_phase_simple(avg_knee_angle)


# =============================
# 3) Rep 카운팅
# =============================
def count_reps(phases: List[str]) -> List[int]:
    """
    Rep 카운팅.
    READY -> BOTTOM -> (READY or FINISH) = 1 rep
    """
    rep_ids = [0] * len(phases)
    current_rep = 0
    seen_bottom = False
    started = False

    for i, ph in enumerate(phases):
        if not started and ph == "READY":
            started = True

        if started:
            if ph == "BOTTOM":
                seen_bottom = True
            elif ph in ("READY", "FINISH") and seen_bottom:
                current_rep += 1
                seen_bottom = False

        rep_ids[i] = current_rep

    return rep_ids


def count_reps_with_context(phases: List[str], angles: List[float]) -> Tuple[List[int], List[str]]:
    """
    Context를 활용한 정확한 Phase 및 Rep 카운팅.
    Returns: (rep_ids, refined_phases)
    """
    n = len(phases)
    refined_phases = ["UNKNOWN"] * n
    rep_ids = [0] * n

    current_rep = 0
    prev_phase = "UNKNOWN"
    prev_angle = None
    seen_bottom = False
    started = False

    for i in range(n):
        ang = angles[i]

        # Phase 분류 (context 활용)
        ph = classify_phase_with_context(ang, prev_phase, prev_angle)
        refined_phases[i] = ph

        # Rep 카운팅
        if not started and ph == "READY":
            started = True

        if started:
            if ph == "BOTTOM":
                seen_bottom = True
            elif ph in ("READY", "FINISH") and seen_bottom:
                current_rep += 1
                seen_bottom = False

        rep_ids[i] = current_rep
        prev_phase = ph
        prev_angle = ang

    return rep_ids, refined_phases


# =============================
# 4) 피드백 Feature 계산 (3D)
# =============================
def compute_features(
    frame: np.ndarray,
    ref_frame: np.ndarray,
) -> Dict[str, Optional[float]]:
    """
    한 프레임의 피드백 특성 추출.

    Args:
        frame: (49, 3) 관절 좌표
        ref_frame: (49, 3) 기준 자세 (첫 READY 프레임)
    """
    feats: Dict[str, Optional[float]] = {
        "knee_angle_right": None,      # 오른쪽 무릎 각도
        "knee_angle_left": None,       # 왼쪽 무릎 각도
        "knee_angle_avg": None,        # 평균 무릎 각도
        "forward_lean": None,          # 1. 상체 전방 기울임
        "back_angle": None,            # 2,3. 허리 각도 (어깨-힙-무릎)
        "hip_back_ratio": None,        # 4. 엉덩이 뒤로 빠진 정도
        "heel_lift_right": None,       # 5. 오른쪽 발꿈치 들림
        "heel_lift_left": None,        # 5. 왼쪽 발꿈치 들림
        "toe_lift_right": None,        # 5. 오른쪽 발끝 들림
        "toe_lift_left": None,         # 5. 왼쪽 발끝 들림
        "knee_valgus": None,           # 6. 무릎 안쪽 모임 비율
        "knee_over_toe_right": None,   # 오른쪽 무릎-발끝 초과 거리
        "knee_over_toe_left": None,    # 왼쪽 무릎-발끝 초과 거리
        "asymmetry": None,             # 좌우 비대칭 (무릎 각도 차이)
        "hip_height": None,            # 엉덩이 높이 (정규화)
        "depth_score": None,           # 깊이 점수 (낮을수록 깊음)
    }

    # (1) 무릎 각도
    r_knee = angle_3d(frame[J.R_HIP], frame[J.R_KNEE], frame[J.R_ANKLE])
    l_knee = angle_3d(frame[J.L_HIP], frame[J.L_KNEE], frame[J.L_ANKLE])
    feats["knee_angle_right"] = r_knee
    feats["knee_angle_left"] = l_knee

    if not math.isnan(r_knee) and not math.isnan(l_knee):
        feats["knee_angle_avg"] = (r_knee + l_knee) / 2.0
        feats["asymmetry"] = abs(r_knee - l_knee)
    elif not math.isnan(r_knee):
        feats["knee_angle_avg"] = r_knee
    elif not math.isnan(l_knee):
        feats["knee_angle_avg"] = l_knee

    # (2) 상체 전방 기울임 (Neck -> MidHip 벡터의 수평/수직 비율)
    neck = frame[J.NECK]
    midhip = frame[J.MID_HIP]
    spine_vec = neck - midhip
    spine_len = np.linalg.norm(spine_vec)
    if spine_len > 1e-6:
        horizontal = math.sqrt(spine_vec[0]**2 + spine_vec[2]**2)
        feats["forward_lean"] = horizontal / spine_len

    # (2-1) 허리 각도 (어깨 중심 - 힙 - 무릎 중심)
    # 등이 굽으면 각도가 작아지고, 과신전되면 각도가 커짐
    shoulder_mid = midpoint(frame[J.R_SHOULDER], frame[J.L_SHOULDER])
    knee_mid = midpoint(frame[J.R_KNEE], frame[J.L_KNEE])
    back_ang = angle_3d(shoulder_mid, midhip, knee_mid)
    feats["back_angle"] = back_ang

    # (2-2) 엉덩이가 뒤로 빠진 정도
    # hip과 ankle의 수평 거리 / 다리 길이 비율
    ankle_mid = midpoint(frame[J.R_ANKLE], frame[J.L_ANKLE])
    hip_ankle_horizontal = math.sqrt(
        (midhip[0] - ankle_mid[0])**2 + (midhip[2] - ankle_mid[2])**2
    )
    leg_length = dist3(midhip, knee_mid) + dist3(knee_mid, ankle_mid)
    if leg_length > 1e-6:
        feats["hip_back_ratio"] = hip_ankle_horizontal / leg_length

    # (3) 무릎 Valgus (안쪽 모임)
    # 무릎 간격 / 발목 간격 비율 - 낮으면 무릎이 안쪽으로 모임
    knee_dist = dist3(frame[J.R_KNEE], frame[J.L_KNEE])
    ankle_dist = dist3(frame[J.R_ANKLE], frame[J.L_ANKLE])
    if ankle_dist > 1e-6:
        feats["knee_valgus"] = knee_dist / ankle_dist

    # (4) 무릎이 발끝 넘어가는지
    # 오른쪽
    r_knee_pos = frame[J.R_KNEE]
    r_toe_pos = frame[J.R_BIG_TOE]
    r_ankle_pos = frame[J.R_ANKLE]
    r_foot_dir = r_toe_pos - r_ankle_pos
    r_foot_len = np.linalg.norm(r_foot_dir[[0, 2]])
    if r_foot_len > 1e-6:
        r_knee_to_toe = r_knee_pos - r_toe_pos
        r_proj = np.dot(r_knee_to_toe[[0, 2]], r_foot_dir[[0, 2]]) / r_foot_len
        feats["knee_over_toe_right"] = float(r_proj)

    # 왼쪽
    l_knee_pos = frame[J.L_KNEE]
    l_toe_pos = frame[J.L_BIG_TOE]
    l_ankle_pos = frame[J.L_ANKLE]
    l_foot_dir = l_toe_pos - l_ankle_pos
    l_foot_len = np.linalg.norm(l_foot_dir[[0, 2]])
    if l_foot_len > 1e-6:
        l_knee_to_toe = l_knee_pos - l_toe_pos
        l_proj = np.dot(l_knee_to_toe[[0, 2]], l_foot_dir[[0, 2]]) / l_foot_len
        feats["knee_over_toe_left"] = float(l_proj)

    # (5) 발 들림 (발꿈치 + 발끝)
    # 오른쪽 발꿈치
    r_heel_y = frame[J.R_HEEL][1]
    r_ankle_y = frame[J.R_ANKLE][1]
    r_heel_ref_y = ref_frame[J.R_HEEL][1]
    r_ankle_ref_y = ref_frame[J.R_ANKLE][1]
    r_ref_gap = r_heel_ref_y - r_ankle_ref_y
    r_cur_gap = r_heel_y - r_ankle_y
    feats["heel_lift_right"] = float(r_ref_gap - r_cur_gap)

    # 왼쪽 발꿈치
    l_heel_y = frame[J.L_HEEL][1]
    l_ankle_y = frame[J.L_ANKLE][1]
    l_heel_ref_y = ref_frame[J.L_HEEL][1]
    l_ankle_ref_y = ref_frame[J.L_ANKLE][1]
    l_ref_gap = l_heel_ref_y - l_ankle_ref_y
    l_cur_gap = l_heel_y - l_ankle_y
    feats["heel_lift_left"] = float(l_ref_gap - l_cur_gap)

    # 오른쪽 발끝 들림
    r_toe_y = frame[J.R_BIG_TOE][1]
    r_toe_ref_y = ref_frame[J.R_BIG_TOE][1]
    r_toe_ref_gap = r_toe_ref_y - r_ankle_ref_y
    r_toe_cur_gap = r_toe_y - r_ankle_y
    feats["toe_lift_right"] = float(r_toe_ref_gap - r_toe_cur_gap)

    # 왼쪽 발끝 들림
    l_toe_y = frame[J.L_BIG_TOE][1]
    l_toe_ref_y = ref_frame[J.L_BIG_TOE][1]
    l_toe_ref_gap = l_toe_ref_y - l_ankle_ref_y
    l_toe_cur_gap = l_toe_y - l_ankle_y
    feats["toe_lift_left"] = float(l_toe_ref_gap - l_toe_cur_gap)

    # (6) 엉덩이 높이 (기준 대비 정규화)
    hip_y = frame[J.MID_HIP][1]
    ref_hip_y = ref_frame[J.MID_HIP][1]
    ref_ankle_y = (ref_frame[J.R_ANKLE][1] + ref_frame[J.L_ANKLE][1]) / 2.0
    body_height = abs(ref_hip_y - ref_ankle_y)
    if body_height > 1e-6:
        feats["hip_height"] = (hip_y - ref_ankle_y) / body_height

    # (7) 깊이 점수 (평균 무릎 각도 기반)
    if feats["knee_angle_avg"] is not None:
        feats["depth_score"] = feats["knee_angle_avg"]

    return feats


def compute_flags(feats: Dict[str, Optional[float]], phase: str) -> Dict[str, Optional[bool]]:
    """Phase별 피드백 플래그 계산"""
    flags: Dict[str, Optional[bool]] = {
        "torso_upright": None,         # 1. 상체 과도하게 숙이지 않음
        "back_not_rounded": None,      # 2. 허리 꺾이지 않음 (등 굽지 않음)
        "back_not_hyperextended": None,# 3. 허리 과신전 안됨
        "hip_not_too_back": None,      # 4. 엉덩이 과도하게 뒤로 안빠짐
        "feet_grounded": None,         # 5. 발이 지면에서 떨어지지 않음
        "knee_tracking": None,         # 6. 무릎 안쪽 모임 없음
        "knee_safe_right": None,       # 무릎-발끝 정렬
        "knee_safe_left": None,
        "symmetric": None,             # 좌우 대칭
        "depth_ok": None,              # 적절한 깊이
    }

    # 1. 상체 과도하게 숙이지 않음
    if feats["forward_lean"] is not None:
        flags["torso_upright"] = (feats["forward_lean"] <= FORWARD_LEAN_MAX)

    # 2. 허리 꺾이지 않음 (등이 굽지 않음)
    if feats["back_angle"] is not None:
        flags["back_not_rounded"] = (feats["back_angle"] >= BACK_ROUNDING_MIN)

    # 3. 허리 과신전 안됨
    if feats["back_angle"] is not None:
        flags["back_not_hyperextended"] = (feats["back_angle"] <= BACK_HYPEREXTENSION_MAX)

    # 4. 엉덩이 과도하게 뒤로 안빠짐
    if feats["hip_back_ratio"] is not None:
        flags["hip_not_too_back"] = (feats["hip_back_ratio"] <= HIP_BACK_MAX)

    # 5. 발이 지면에서 떨어지지 않음 (발꿈치 + 발끝 모두 체크)
    heel_ok = True
    toe_ok = True
    if feats["heel_lift_right"] is not None:
        heel_ok = heel_ok and (feats["heel_lift_right"] <= HEEL_LIFT_MAX)
    if feats["heel_lift_left"] is not None:
        heel_ok = heel_ok and (feats["heel_lift_left"] <= HEEL_LIFT_MAX)
    if feats["toe_lift_right"] is not None:
        toe_ok = toe_ok and (feats["toe_lift_right"] <= TOE_LIFT_MAX)
    if feats["toe_lift_left"] is not None:
        toe_ok = toe_ok and (feats["toe_lift_left"] <= TOE_LIFT_MAX)
    flags["feet_grounded"] = heel_ok and toe_ok

    # 6. 무릎 안쪽 모임 없음 (특히 UP 구간에서 중요)
    if feats["knee_valgus"] is not None:
        flags["knee_tracking"] = (feats["knee_valgus"] >= KNEE_VALGUS_MIN)

    # 무릎-발끝 정렬
    if feats["knee_over_toe_right"] is not None:
        flags["knee_safe_right"] = (feats["knee_over_toe_right"] <= KNEE_OVER_TOE_MAX)
    if feats["knee_over_toe_left"] is not None:
        flags["knee_safe_left"] = (feats["knee_over_toe_left"] <= KNEE_OVER_TOE_MAX)

    # 좌우 대칭
    if feats["asymmetry"] is not None:
        flags["symmetric"] = (feats["asymmetry"] <= ASYMMETRY_MAX)

    # 깊이 (BOTTOM 구간에서만 체크)
    if phase == "BOTTOM" and feats["depth_score"] is not None:
        depth = feats["depth_score"]
        flags["depth_ok"] = (depth <= DEPTH_TOO_SHALLOW and depth >= DEPTH_TOO_DEEP)

    return flags


# =============================
# 5) Rep 요약
# =============================
@dataclass
class RepSummary:
    rep_id: int
    frames: List[int] = field(default_factory=list)
    min_knee_angle: Optional[float] = None
    max_knee_angle: Optional[float] = None
    forward_lean_max: Optional[float] = None
    knee_valgus_min: Optional[float] = None
    knee_over_toe_max: Optional[float] = None
    heel_lift_max: Optional[float] = None
    asymmetry_max: Optional[float] = None
    depth_ok: Optional[bool] = None


def _upd_max(cur, val):
    if val is None or (isinstance(val, float) and math.isnan(val)):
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
        r.knee_valgus_min = _upd_min(r.knee_valgus_min, fe.get("knee_valgus"))

        # 양쪽 중 큰 값 사용
        kot_r = fe.get("knee_over_toe_right")
        kot_l = fe.get("knee_over_toe_left")
        kot_max = max(
            kot_r if kot_r is not None else float('-inf'),
            kot_l if kot_l is not None else float('-inf')
        )
        if kot_max != float('-inf'):
            r.knee_over_toe_max = _upd_max(r.knee_over_toe_max, kot_max)

        hl_r = fe.get("heel_lift_right")
        hl_l = fe.get("heel_lift_left")
        hl_max = max(
            hl_r if hl_r is not None else float('-inf'),
            hl_l if hl_l is not None else float('-inf')
        )
        if hl_max != float('-inf'):
            r.heel_lift_max = _upd_max(r.heel_lift_max, hl_max)

        r.asymmetry_max = _upd_max(r.asymmetry_max, fe.get("asymmetry"))

    # 깊이 판정
    for r in rep_map.values():
        if r.min_knee_angle is not None:
            r.depth_ok = (r.min_knee_angle <= DEPTH_TOO_SHALLOW and
                         r.min_knee_angle >= DEPTH_TOO_DEEP)

    return rep_map


# =============================
# 6) 데이터 로딩
# =============================
def load_subject_sequence(subject_path: str) -> np.ndarray:
    """
    한 Subject의 Squats 폴더에서 전체 시퀀스를 로드.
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

    # 1) 무릎 각도 계산
    knee_angles_avg = []
    knee_angles_right = []
    knee_angles_left = []

    for i in range(N):
        r_knee, l_knee = get_knee_angles(sequence[i])
        knee_angles_right.append(r_knee)
        knee_angles_left.append(l_knee)

        if not math.isnan(r_knee) and not math.isnan(l_knee):
            knee_angles_avg.append((r_knee + l_knee) / 2.0)
        elif not math.isnan(r_knee):
            knee_angles_avg.append(r_knee)
        elif not math.isnan(l_knee):
            knee_angles_avg.append(l_knee)
        else:
            knee_angles_avg.append(float('nan'))

    # 2) Phase 분류 (context 활용)
    rep_ids, phases = count_reps_with_context(
        [classify_phase_simple(a) for a in knee_angles_avg],
        knee_angles_avg
    )

    # 3) 기준 자세 (첫 READY 프레임)
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "READY":
            ref_idx = i
            break
    ref_frame = sequence[ref_idx]

    # 4) 프레임별 features & flags
    all_feats = []
    all_flags = []
    for i in range(N):
        feats = compute_features(sequence[i], ref_frame)
        flags = compute_flags(feats, phases[i])
        all_feats.append(feats)
        all_flags.append(flags)

    # 5) Rep 요약
    rep_map = build_rep_summaries(rep_ids, knee_angles_avg, all_feats)

    # 6) Frame rows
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
            "knee_angle_right": fmt(knee_angles_right[i]),
            "knee_angle_left": fmt(knee_angles_left[i]),
            "knee_angle_avg": fmt(knee_angles_avg[i]),
            "phase": phases[i],
            "rep_id": rep_ids[i],
            "forward_lean": fmt(fe["forward_lean"]),
            "knee_valgus": fmt(fe["knee_valgus"]),
            "knee_over_toe_right": fmt(fe["knee_over_toe_right"]),
            "knee_over_toe_left": fmt(fe["knee_over_toe_left"]),
            "heel_lift_right": fmt(fe["heel_lift_right"]),
            "heel_lift_left": fmt(fe["heel_lift_left"]),
            "asymmetry": fmt(fe["asymmetry"]),
            "torso_upright": "" if fl["torso_upright"] is None else int(fl["torso_upright"]),
            "knee_tracking": "" if fl["knee_tracking"] is None else int(fl["knee_tracking"]),
            "knee_safe_right": "" if fl["knee_safe_right"] is None else int(fl["knee_safe_right"]),
            "knee_safe_left": "" if fl["knee_safe_left"] is None else int(fl["knee_safe_left"]),
            "heel_grounded_right": "" if fl["heel_grounded_right"] is None else int(fl["heel_grounded_right"]),
            "heel_grounded_left": "" if fl["heel_grounded_left"] is None else int(fl["heel_grounded_left"]),
            "symmetric": "" if fl["symmetric"] is None else int(fl["symmetric"]),
            "depth_ok": "" if fl["depth_ok"] is None else int(fl["depth_ok"]),
        })

    # 7) Rep rows
    rep_rows = []
    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        rep_rows.append({
            "rep_id": r.rep_id,
            "frame_count": len(r.frames),
            "min_knee_angle": "" if r.min_knee_angle is None else round(r.min_knee_angle, 1),
            "max_knee_angle": "" if r.max_knee_angle is None else round(r.max_knee_angle, 1),
            "forward_lean_max": "" if r.forward_lean_max is None else round(r.forward_lean_max, 4),
            "knee_valgus_min": "" if r.knee_valgus_min is None else round(r.knee_valgus_min, 4),
            "knee_over_toe_max": "" if r.knee_over_toe_max is None else round(r.knee_over_toe_max, 4),
            "heel_lift_max": "" if r.heel_lift_max is None else round(r.heel_lift_max, 4),
            "asymmetry_max": "" if r.asymmetry_max is None else round(r.asymmetry_max, 1),
            "depth_ok": "" if r.depth_ok is None else int(r.depth_ok),
        })

    return frame_rows, rep_rows, rep_map


# =============================
# 8) 메인 실행
# =============================
def main(subject_path: str, out_frame_csv: str, out_rep_csv: str):
    """한 Subject의 Squats 시퀀스 분석"""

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
        "rep_id", "frame_count", "min_knee_angle", "max_knee_angle",
        "forward_lean_max", "knee_valgus_min", "knee_over_toe_max",
        "heel_lift_max", "asymmetry_max", "depth_ok",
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
        lean_str = f"lean={r.forward_lean_max:.3f}" if r.forward_lean_max else ""
        print(f"  Rep {rid}: knee=[{r.min_knee_angle:.0f}-{r.max_knee_angle:.0f}], "
              f"{lean_str}, depth_ok={r.depth_ok}")


if __name__ == "__main__":
    import sys

    if len(sys.argv) < 2:
        print("Usage: python label_squat_3d.py <subject_squats_path> [out_frame_csv] [out_rep_csv]")
        print("Example: python label_squat_3d.py MIADatasetOfficial/train/Subject1/Squats")
        sys.exit(1)

    subject_path = sys.argv[1]
    base_name = os.path.basename(os.path.dirname(subject_path)) + "_Squat"

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    out_frame = sys.argv[2] if len(sys.argv) >= 3 else os.path.join(out_dir, f"labels_{base_name}_3d.csv")
    out_rep = sys.argv[3] if len(sys.argv) >= 4 else os.path.join(out_dir, f"rep_{base_name}_3d.csv")

    main(subject_path, out_frame, out_rep)
