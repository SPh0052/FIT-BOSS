import json
import math
import csv
import os
from dataclasses import dataclass, field
from typing import Dict, Tuple, Optional, List

# =============================
# 0) 설정
# =============================
SIDE = "Left"  # 분석할 팔 (미러링: 사용자 오른팔 = 카메라 Left)

# --- Phase 임계값 (3D 각도 기준) ---
EXTENDED_THRESH = 140.0   # 이 이상이면 팔 펴짐(EXT)
CURLED_THRESH   = 100.0   # 이 이하이면 팔 접힘(CURL)

# --- 품질 피드백 임계값 ---
ELBOW_DRIFT_MAX     = 50.0    # 팔꿈치 위치 이동 허용 (3D 유클리드 거리) - 높을수록 덜 민감
SHOULDER_HIKE_MAX   = 3.0    # 어깨 y 상승 허용량
WRIST_NEUTRAL_MIN   = 155.0  # 손목 중립 각도 최소
SPINE_TILT_MAX      = 0.20   # 척추 기울기 (수직 대비 비율)

# --- ROM 임계값 ---
ROM_MAX_FLEX_BAD = 80.0   # 수축 부족: 최소각이 이보다 크면 부족
ROM_MAX_EXT_BAD  = 150.0  # 이완 부족: 최대각이 이보다 작으면 부족


# =============================
# 1) 관절 이름 정규화
# =============================
NAME_MAP = {
    "Nose": "Nose", "Neck": "Neck",
    "Right Shoulder": "RShoulder", "Right Elbow": "RElbow", "Right Wrist": "RWrist",
    "Left Shoulder": "LShoulder", "Left Elbow": "LElbow", "Left Wrist": "LWrist",
    "Right Hip": "RHip", "Left Hip": "LHip",
    "Right Knee": "RKnee", "Left Knee": "LKnee",
    "Right Ankle": "RAnkle", "Left Ankle": "LAnkle",
    "Right Palm": "RPalm", "Left Palm": "LPalm",
    "Back": "Back", "Waist": "Waist",
    "Right Foot": "RFoot", "Left Foot": "LFoot",
}

Vec3 = Tuple[float, float, float]


def get_pt3(pts: Dict, key: str) -> Optional[Vec3]:
    if key in pts and isinstance(pts[key], dict):
        p = pts[key]
        if "x" in p and "y" in p and "z" in p:
            return (float(p["x"]), float(p["y"]), float(p["z"]))
    return None


def normalize_pts(raw_pts: Dict) -> Dict[str, Vec3]:
    out = {}
    for k, v in raw_pts.items():
        nk = NAME_MAP.get(k)
        if nk is None:
            continue
        pt = get_pt3(raw_pts, k)
        if pt is not None:
            out[nk] = pt
    # MidHip
    if "LHip" in out and "RHip" in out:
        l, r = out["LHip"], out["RHip"]
        out["MidHip"] = ((l[0]+r[0])/2, (l[1]+r[1])/2, (l[2]+r[2])/2)
    return out


# =============================
# 2) 기하 유틸 (3D)
# =============================
def dist3(p: Vec3, q: Vec3) -> float:
    return math.sqrt((p[0]-q[0])**2 + (p[1]-q[1])**2 + (p[2]-q[2])**2)


def angle_3d(a: Vec3, b: Vec3, c: Vec3) -> Optional[float]:
    """∠ABC (b가 꼭지점), 3D 벡터 내적"""
    ba = (a[0]-b[0], a[1]-b[1], a[2]-b[2])
    bc = (c[0]-b[0], c[1]-b[1], c[2]-b[2])
    na = math.sqrt(ba[0]**2 + ba[1]**2 + ba[2]**2)
    nc = math.sqrt(bc[0]**2 + bc[1]**2 + bc[2]**2)
    if na < 1e-6 or nc < 1e-6:
        return None
    dot = ba[0]*bc[0] + ba[1]*bc[1] + ba[2]*bc[2]
    cosv = max(-1.0, min(1.0, dot / (na * nc)))
    return math.degrees(math.acos(cosv))


# =============================
# 3) Phase 분류 (프레임 독립)
# =============================
def classify_phase(angle: Optional[float]) -> str:
    """비연속 키프레임이므로 프레임 독립적으로 분류"""
    if angle is None:
        return "unknown"
    if angle >= EXTENDED_THRESH:
        return "EXT"
    elif angle <= CURLED_THRESH:
        return "CURL"
    else:
        return "MID"


# =============================
# 4) Rep 카운팅 (EXT->CURL->EXT = 1 rep)
# =============================
def count_reps(phases: List[str]) -> List[int]:
    """
    각 프레임에 rep_id를 할당.
    EXT에서 시작 -> CURL을 만남 -> 다시 EXT로 복귀하면 1 rep 완료.
    """
    rep_ids = [0] * len(phases)
    current_rep = 0
    seen_curl = False
    started = False

    for i, ph in enumerate(phases):
        if not started and ph == "EXT":
            started = True

        if started:
            if ph == "CURL":
                seen_curl = True
            elif ph == "EXT" and seen_curl:
                current_rep += 1
                seen_curl = False

        rep_ids[i] = current_rep

    return rep_ids


# =============================
# 5) 피드백 Feature 계산 (3D)
# =============================
def compute_features(
    pts: Dict[str, Vec3],
    ref_pts: Dict[str, Vec3],
    side: str = "R",
) -> Dict[str, Optional[float]]:
    S = side + "Shoulder"
    E = side + "Elbow"
    W = side + "Wrist"
    P = side + "Palm"

    feats: Dict[str, Optional[float]] = {
        "elbow_angle": None,
        "elbow_drift": None,
        "shoulder_hike": None,
        "upper_arm_swing_angle": None,
        "wrist_angle": None,
        "spine_tilt": None,
        "torso_sway": None,
    }

    # (1) 팔꿈치 각도
    if S in pts and E in pts and W in pts:
        feats["elbow_angle"] = angle_3d(pts[S], pts[E], pts[W])

    # (2) 팔꿈치 이동량 (기준 자세 대비)
    if E in pts and E in ref_pts:
        feats["elbow_drift"] = dist3(pts[E], ref_pts[E])

    # (3) 어깨 으쓱 (y축 기준, y가 위쪽이 큰 좌표계)
    if S in pts and S in ref_pts:
        feats["shoulder_hike"] = pts[S][1] - ref_pts[S][1]

    # (4) 상완 들림 각도 (MidHip -> Shoulder -> Elbow)
    if "MidHip" in pts and S in pts and E in pts:
        feats["upper_arm_swing_angle"] = angle_3d(pts["MidHip"], pts[S], pts[E])

    # (5) 손목 중립 (Elbow -> Wrist -> Palm)
    if E in pts and W in pts and P in pts:
        feats["wrist_angle"] = angle_3d(pts[E], pts[W], pts[P])

    # (6) 척추 기울기 (MidHip -> Neck, 수직 대비 기울기)
    if "MidHip" in pts and "Neck" in pts:
        vx = pts["Neck"][0] - pts["MidHip"][0]
        vy = pts["Neck"][1] - pts["MidHip"][1]
        vz = pts["Neck"][2] - pts["MidHip"][2]
        norm = math.sqrt(vx**2 + vy**2 + vz**2)
        if norm > 1e-6:
            horizontal = math.sqrt(vx**2 + vz**2)
            feats["spine_tilt"] = horizontal / norm

    # (7) 몸통 흔들림 (MidHip 이동)
    if "MidHip" in pts and "MidHip" in ref_pts:
        feats["torso_sway"] = dist3(pts["MidHip"], ref_pts["MidHip"])

    return feats


def compute_flags(feats: Dict[str, Optional[float]], phase: str) -> Dict[str, Optional[bool]]:
    flags: Dict[str, Optional[bool]] = {
        "elbow_fixed": None,
        "wrist_neutral": None,
        "spine_neutral": None,
        "no_shrug": None,
    }

    if feats["elbow_drift"] is not None:
        flags["elbow_fixed"] = (feats["elbow_drift"] <= ELBOW_DRIFT_MAX)

    if feats["wrist_angle"] is not None:
        flags["wrist_neutral"] = (feats["wrist_angle"] >= WRIST_NEUTRAL_MIN)

    if feats["spine_tilt"] is not None:
        flags["spine_neutral"] = (feats["spine_tilt"] <= SPINE_TILT_MAX)

    if feats["shoulder_hike"] is not None:
        if phase == "CURL":
            flags["no_shrug"] = (feats["shoulder_hike"] <= SHOULDER_HIKE_MAX)
        else:
            flags["no_shrug"] = True

    return flags


# =============================
# 6) Rep 요약
# =============================
@dataclass
class RepSummary:
    rep_id: int
    frames: List[int] = field(default_factory=list)
    min_angle: Optional[float] = None
    max_angle: Optional[float] = None
    elbow_drift_max: Optional[float] = None
    shoulder_hike_max: Optional[float] = None
    wrist_angle_min: Optional[float] = None
    torso_sway_max: Optional[float] = None
    rom_ok: Optional[bool] = None


def _upd_max(cur, val):
    if val is None: return cur
    if cur is None: return val
    return max(cur, val)


def _upd_min(cur, val):
    if val is None: return cur
    if cur is None: return val
    return min(cur, val)


def build_rep_summaries(
    rep_ids: List[int],
    angles: List[Optional[float]],
    all_feats: List[Dict],
) -> Dict[int, RepSummary]:
    rep_map: Dict[int, RepSummary] = {}

    for i, rid in enumerate(rep_ids):
        if rid == 0:
            continue  # rep 0 = 아직 첫 rep 완료 전
        if rid not in rep_map:
            rep_map[rid] = RepSummary(rep_id=rid)
        r = rep_map[rid]
        r.frames.append(i)
        r.min_angle = _upd_min(r.min_angle, angles[i])
        r.max_angle = _upd_max(r.max_angle, angles[i])
        r.elbow_drift_max = _upd_max(r.elbow_drift_max, all_feats[i].get("elbow_drift"))
        r.shoulder_hike_max = _upd_max(r.shoulder_hike_max, all_feats[i].get("shoulder_hike"))
        r.wrist_angle_min = _upd_min(r.wrist_angle_min, all_feats[i].get("wrist_angle"))
        r.torso_sway_max = _upd_max(r.torso_sway_max, all_feats[i].get("torso_sway"))

    # ROM 판정
    for r in rep_map.values():
        if r.min_angle is not None and r.max_angle is not None:
            rom_bad = (r.min_angle > ROM_MAX_FLEX_BAD) or (r.max_angle < ROM_MAX_EXT_BAD)
            r.rom_ok = not rom_bad

    return rep_map


# =============================
# 7) 메인
# =============================
def main(input_json: str, out_frame_csv: str, out_rep_csv: str, side: str = SIDE):
    with open(input_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    frames = data.get("frames", [])
    if not frames:
        raise ValueError("frames가 비어있습니다.")

    prefix = "R" if side == "Right" else "L"

    # 1) pts 시퀀스
    pts_seq = [normalize_pts(fr.get("pts", {})) for fr in frames]

    # 2) elbow angle (스무딩 없이 원본 사용)
    angles: List[Optional[float]] = []
    for pts in pts_seq:
        S, E, W = prefix+"Shoulder", prefix+"Elbow", prefix+"Wrist"
        if S in pts and E in pts and W in pts:
            angles.append(angle_3d(pts[S], pts[E], pts[W]))
        else:
            angles.append(None)

    # 3) phase 분류 (프레임 독립)
    phases = [classify_phase(a) for a in angles]

    # 4) rep 카운팅
    rep_ids = count_reps(phases)

    # 5) ref 자세 = 첫 EXT 프레임
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "EXT":
            ref_idx = i
            break
    ref_pts = pts_seq[ref_idx]

    # 6) 프레임별 features & flags
    all_feats = []
    all_flags = []
    for i in range(len(frames)):
        feats = compute_features(pts_seq[i], ref_pts, side=prefix)
        flags = compute_flags(feats, phases[i])
        all_feats.append(feats)
        all_flags.append(flags)

    # 7) rep 요약
    rep_map = build_rep_summaries(rep_ids, angles, all_feats)

    # 8) frame CSV
    frame_rows = []
    for i in range(len(frames)):
        fe = all_feats[i]
        fl = all_flags[i]
        frame_rows.append({
            "frame_idx": i,
            "elbow_angle": "" if angles[i] is None else round(angles[i], 3),
            "phase": phases[i],
            "rep_id": rep_ids[i],
            "elbow_drift": "" if fe["elbow_drift"] is None else round(fe["elbow_drift"], 4),
            "shoulder_hike": "" if fe["shoulder_hike"] is None else round(fe["shoulder_hike"], 4),
            "upper_arm_swing_angle": "" if fe["upper_arm_swing_angle"] is None else round(fe["upper_arm_swing_angle"], 3),
            "wrist_angle": "" if fe["wrist_angle"] is None else round(fe["wrist_angle"], 3),
            "spine_tilt": "" if fe["spine_tilt"] is None else round(fe["spine_tilt"], 4),
            "torso_sway": "" if fe["torso_sway"] is None else round(fe["torso_sway"], 4),
            "elbow_fixed": "" if fl["elbow_fixed"] is None else int(fl["elbow_fixed"]),
            "wrist_neutral": "" if fl["wrist_neutral"] is None else int(fl["wrist_neutral"]),
            "spine_neutral": "" if fl["spine_neutral"] is None else int(fl["spine_neutral"]),
            "no_shrug": "" if fl["no_shrug"] is None else int(fl["no_shrug"]),
        })

    # 9) rep CSV
    rep_rows = []
    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        rep_rows.append({
            "rep_id": r.rep_id,
            "frame_count": len(r.frames),
            "min_angle": "" if r.min_angle is None else round(r.min_angle, 3),
            "max_angle": "" if r.max_angle is None else round(r.max_angle, 3),
            "elbow_drift_max": "" if r.elbow_drift_max is None else round(r.elbow_drift_max, 4),
            "shoulder_hike_max": "" if r.shoulder_hike_max is None else round(r.shoulder_hike_max, 4),
            "wrist_angle_min": "" if r.wrist_angle_min is None else round(r.wrist_angle_min, 3),
            "torso_sway_max": "" if r.torso_sway_max is None else round(r.torso_sway_max, 4),
            "rom_ok": "" if r.rom_ok is None else int(r.rom_ok),
        })

    # 10) 저장
    frame_fields = list(frame_rows[0].keys())
    with open(out_frame_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=frame_fields)
        w.writeheader()
        w.writerows(frame_rows)

    rep_fields = list(rep_rows[0].keys()) if rep_rows else [
        "rep_id", "frame_count", "min_angle", "max_angle",
        "elbow_drift_max", "shoulder_hike_max", "wrist_angle_min", "torso_sway_max",
        "rom_ok",
    ]
    with open(out_rep_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rep_fields)
        w.writeheader()
        w.writerows(rep_rows)

    print(f"[OK] Frame labels: {out_frame_csv}")
    print(f"[OK] Rep summary : {out_rep_csv}")
    print(f"[INFO] side={side}, ref_idx={ref_idx}, total_reps={len(rep_map)}")


# =============================
# 8) 실행부
# =============================
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python label_curl_3d.py <input_3d_json> [out_frame_csv] [out_rep_csv]")
        sys.exit(1)

    input_json = sys.argv[1]
    base = os.path.splitext(os.path.basename(input_json))[0]

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    out_frame = sys.argv[2] if len(sys.argv) >= 3 else os.path.join(out_dir, f"labels_{base}_3d.csv")
    out_rep   = sys.argv[3] if len(sys.argv) >= 4 else os.path.join(out_dir, f"rep_{base}_3d.csv")

    main(input_json, out_frame, out_rep, side=SIDE)
