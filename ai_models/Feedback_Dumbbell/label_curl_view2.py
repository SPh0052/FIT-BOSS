import json
import math
import csv
import os
from dataclasses import dataclass
from typing import Dict, Tuple, Optional, List

# =============================
# 0) 설정(튜닝 가능)
# =============================
VIEW_KEY = "view2"          # 우상대각 고정
SIDE = "Right"              # 오른팔 기준

# --- Phase 임계값(히스테리시스) ---
# open(펴짐): 각도가 크다
# close(수축): 각도가 작다
START_ENTER = 160.0   # open 진입(enter)
START_EXIT  = 150.0   # open 유지(exit 기준)
END_ENTER   = 62.0    # close 진입(enter)
END_EXIT    = 70.0    # close 유지(exit 기준)

# --- 노이즈 데드존 ---
DEADZONE_DANG = 0.5   # 각도 변화량(도/프레임) 작은 흔들림 무시

# --- 스무딩 ---
MA_WINDOW = 5         # 각도 이동평균

# --- 품질 플래그 임계값 ---
ELBOW_DRIFT_RATIO_MAX = 0.10    # 팔꿈치 이동(상완 길이 대비)
SHOULDER_HIKE_RATIO_MAX = 0.08  # 어깨 으쓱(몸통 길이 대비)
WRIST_NEUTRAL_MIN_DEG = 155.0   # 손목 중립 근사
SPINE_TILT_MAX = 0.20           # 척추 기울기(수직 대비)

# --- ROM 임계값(2D view2라 완전 절대는 아님, 초기값) ---
ROM_MAX_FLEX_BAD = 70.0         # 수축 부족: 최소각이 70°보다 크면 부족
ROM_MAX_EXT_BAD  = 160.0        # 이완 부족: 최대각이 160°보다 작으면 부족

# --- Cheating(반동) 임계값(초기값: 데이터 보고 조정 권장) ---
CHEATING_ALPHA_MAX = 8.0        # |2차 차분|이 너무 크면 반동 의심


# =============================
# 1) 관절 이름 정규화
# =============================
NAME_MAP = {
    "Nose": "Nose",
    "Neck": "Neck",
    "Right Shoulder": "RShoulder",
    "Right Elbow": "RElbow",
    "Right Wrist": "RWrist",
    "Left Shoulder": "LShoulder",
    "Left Elbow": "LElbow",
    "Left Wrist": "LWrist",
    "Right Hip": "RHip",
    "Left Hip": "LHip",
    "Right Knee": "RKnee",
    "Left Knee": "LKnee",
    "Right Ankle": "RAnkle",
    "Left Ankle": "LAnkle",
    "Right Eye": "REye",
    "Left Eye": "LEye",
    "Right Ear": "REar",
    "Left Ear": "LEar",
    "Right Palm": "RPalm",
    "Left Palm": "LPalm",
}

def get_pt(pts: Dict, key: str) -> Optional[Tuple[float, float]]:
    if key in pts and isinstance(pts[key], dict) and "x" in pts[key] and "y" in pts[key]:
        return float(pts[key]["x"]), float(pts[key]["y"])
    return None

def normalize_pts(raw_pts: Dict) -> Dict[str, Tuple[float, float]]:
    out = {}
    for k in raw_pts.keys():
        nk = NAME_MAP.get(k)
        if nk is None:
            continue
        pt = get_pt(raw_pts, k)
        if pt is not None:
            out[nk] = pt

    # MidHip 생성
    if "LHip" in out and "RHip" in out:
        lx, ly = out["LHip"]
        rx, ry = out["RHip"]
        out["MidHip"] = ((lx + rx) / 2.0, (ly + ry) / 2.0)

    return out


# =============================
# 2) 기하 유틸
# =============================
def dist(p: Tuple[float, float], q: Tuple[float, float]) -> float:
    return math.hypot(p[0] - q[0], p[1] - q[1])

def angle_deg(a: Tuple[float, float], b: Tuple[float, float], c: Tuple[float, float]) -> Optional[float]:
    """∠ABC (b가 꼭지점)"""
    bax, bay = a[0] - b[0], a[1] - b[1]
    bcx, bcy = c[0] - b[0], c[1] - b[1]
    na = math.hypot(bax, bay)
    nc = math.hypot(bcx, bcy)
    if na < 1e-6 or nc < 1e-6:
        return None
    dot = bax * bcx + bay * bcy
    cosv = max(-1.0, min(1.0, dot / (na * nc)))
    return math.degrees(math.acos(cosv))

def moving_average(xs: List[Optional[float]], w: int = 5) -> List[Optional[float]]:
    out = []
    for i in range(len(xs)):
        s, cnt = 0.0, 0
        for j in range(max(0, i - w + 1), i + 1):
            if xs[j] is not None:
                s += xs[j]
                cnt += 1
        out.append(s / cnt if cnt else None)
    return out


# =============================
# 3) Phase & Rep (방식 B: open 복귀 시 rep+1)
# =============================
@dataclass
class PhaseState:
    phase: str = "unknown"
    rep_id: int = 0
    seen_close_in_rep: bool = False  # close를 찍었는지(한 rep 내)

def classify_phase(
    ang: Optional[float],
    dang: Optional[float],
    state: PhaseState,
) -> str:
    """
    open  : 팔 펴짐(각도 큼)
    close : 최대 수축(각도 작음)
    up    : 각도 감소(올리는 중)
    down  : 각도 증가(내리는 중)
    """
    if ang is None:
        return state.phase

    # open (히스테리시스)
    if state.phase != "open" and ang >= START_ENTER:
        return "open"
    if state.phase == "open" and ang >= START_EXIT:
        return "open"

    # close (히스테리시스)
    if state.phase != "close" and ang <= END_ENTER:
        return "close"
    if state.phase == "close" and ang <= END_EXIT:
        return "close"

    # 중간: up/down
    if dang is None:
        return state.phase if state.phase != "unknown" else "down"

    if abs(dang) < DEADZONE_DANG:
        return state.phase if state.phase != "unknown" else "down"

    return "up" if dang < 0 else "down"

def update_rep(state: PhaseState, new_phase: str):
    """
    방식 B:
      open -> close -> open(복귀 시점) 이 1 rep
      즉, close를 한 번 찍은 뒤, open으로 '복귀'하는 순간 rep_id + 1
    """
    prev = state.phase

    # close를 한번이라도 찍었는지 기록
    if new_phase == "close" and prev != "close":
        state.seen_close_in_rep = True

    # open으로 복귀하는 순간 + 이전에 close를 찍었으면 rep +1
    if new_phase == "open" and prev != "open" and state.seen_close_in_rep:
        state.rep_id += 1
        state.seen_close_in_rep = False  # 다음 rep 준비

    state.phase = new_phase


# =============================
# 4) 5종 피드백 Feature 계산
# =============================
def safe_upper_len(ref_pts: Dict[str, Tuple[float, float]]) -> Optional[float]:
    if "RShoulder" in ref_pts and "RElbow" in ref_pts:
        L = dist(ref_pts["RShoulder"], ref_pts["RElbow"])
        return L if L > 1e-6 else None
    return None

def safe_torso_len(ref_pts: Dict[str, Tuple[float, float]]) -> Optional[float]:
    if "Neck" in ref_pts and "MidHip" in ref_pts:
        L = dist(ref_pts["Neck"], ref_pts["MidHip"])
        return L if L > 1e-6 else None
    return None

def compute_features_for_frame(
    pts: Dict[str, Tuple[float, float]],
    ref_pts: Dict[str, Tuple[float, float]],
) -> Dict[str, Optional[float]]:
    """
    반환:
      - elbow_angle
      - elbow_drift_ratio
      - shoulder_hike_ratio
      - upper_arm_swing_angle (몸통 대비 상완 들림 근사)
      - wrist_angle
      - spine_tilt
      - torso_sway_ratio
    """
    feats: Dict[str, Optional[float]] = {
        "elbow_angle": None,
        "elbow_drift_ratio": None,
        "shoulder_hike_ratio": None,
        "upper_arm_swing_angle": None,
        "wrist_angle": None,
        "spine_tilt": None,
        "torso_sway_ratio": None,
    }

    # elbow angle
    if "RShoulder" in pts and "RElbow" in pts and "RWrist" in pts:
        feats["elbow_angle"] = angle_deg(pts["RShoulder"], pts["RElbow"], pts["RWrist"])

    upper_len = safe_upper_len(ref_pts)
    torso_len = safe_torso_len(ref_pts)

    # (1) elbow drift
    if upper_len and "RElbow" in pts and "RElbow" in ref_pts:
        feats["elbow_drift_ratio"] = dist(pts["RElbow"], ref_pts["RElbow"]) / upper_len

    # (2) shoulder hike (y↓ 좌표: 위로 올라가면 y 감소 => ref_y - now_y)
    if torso_len and "RShoulder" in pts and "RShoulder" in ref_pts:
        ref_y = ref_pts["RShoulder"][1]
        now_y = pts["RShoulder"][1]
        feats["shoulder_hike_ratio"] = (ref_y - now_y) / torso_len

    # (2-b) upper arm swing angle (MidHip-RShoulder-RElbow)
    if "MidHip" in pts and "RShoulder" in pts and "RElbow" in pts:
        feats["upper_arm_swing_angle"] = angle_deg(pts["MidHip"], pts["RShoulder"], pts["RElbow"])

    # (3) wrist neutral (RElbow-RWrist-RPalm)
    if "RElbow" in pts and "RWrist" in pts and "RPalm" in pts:
        feats["wrist_angle"] = angle_deg(pts["RElbow"], pts["RWrist"], pts["RPalm"])

    # spine tilt (MidHip->Neck 벡터가 수직에 가까운지)
    if "MidHip" in pts and "Neck" in pts:
        vx = pts["Neck"][0] - pts["MidHip"][0]
        vy = pts["Neck"][1] - pts["MidHip"][1]
        norm = math.hypot(vx, vy)
        if norm > 1e-6:
            feats["spine_tilt"] = abs(vx) / norm

    # torso sway (MidHip 이동)
    if torso_len and "MidHip" in pts and "MidHip" in ref_pts:
        feats["torso_sway_ratio"] = dist(pts["MidHip"], ref_pts["MidHip"]) / torso_len

    return feats

def compute_quality_flags_from_features(
    feats: Dict[str, Optional[float]],
    phase: str
) -> Dict[str, Optional[bool]]:
    flags: Dict[str, Optional[bool]] = {
        "elbow_fixed": None,
        "wrist_neutral": None,
        "spine_neutral": None,
        "no_shrug": None,
    }

    if feats["elbow_drift_ratio"] is not None:
        flags["elbow_fixed"] = (feats["elbow_drift_ratio"] <= ELBOW_DRIFT_RATIO_MAX)

    if feats["wrist_angle"] is not None:
        flags["wrist_neutral"] = (feats["wrist_angle"] >= WRIST_NEUTRAL_MIN_DEG)

    if feats["spine_tilt"] is not None:
        flags["spine_neutral"] = (feats["spine_tilt"] <= SPINE_TILT_MAX)

    # 어깨 으쓱은 close에서만 강하게 체크
    if feats["shoulder_hike_ratio"] is not None:
        if phase == "close":
            flags["no_shrug"] = (feats["shoulder_hike_ratio"] <= SHOULDER_HIKE_RATIO_MAX)
        else:
            flags["no_shrug"] = True

    return flags


# =============================
# 5) rep 요약(ROM + Cheating)
# =============================
@dataclass
class RepSummary:
    rep_id: int
    start_frame: Optional[int] = None
    close_frame: Optional[int] = None
    end_frame: Optional[int] = None  # open 복귀 프레임(즉 rep 완료 프레임)

    max_ext: Optional[float] = None
    max_flex: Optional[float] = None

    elbow_drift_max: Optional[float] = None
    shoulder_hike_max: Optional[float] = None
    wrist_angle_min: Optional[float] = None
    torso_sway_max: Optional[float] = None

    max_abs_omega: Optional[float] = None
    max_abs_alpha: Optional[float] = None

    rom_ok: Optional[bool] = None
    cheating_ok: Optional[bool] = None

def upd_max(cur: Optional[float], val: Optional[float]) -> Optional[float]:
    if val is None:
        return cur
    if cur is None:
        return val
    return val if val > cur else cur

def upd_min(cur: Optional[float], val: Optional[float]) -> Optional[float]:
    if val is None:
        return cur
    if cur is None:
        return val
    return val if val < cur else cur


# =============================
# 6) 메인: JSON -> frame CSV + rep CSV
# =============================
def main(input_json_path: str, out_frame_csv: str, out_rep_csv: str, view_key: str = VIEW_KEY):
    with open(input_json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    frames = data.get("frames", [])
    if not frames:
        raise ValueError("frames가 비어있습니다. 여러 프레임이 있는 JSON을 넣어주세요.")

    # 1) pts 시퀀스 구성 (view2만)
    pts_seq: List[Dict[str, Tuple[float, float]]] = []
    img_keys: List[str] = []
    active_mask: List[bool] = []

    for fr in frames:
        v = fr.get(view_key)
        if not v or v.get("active") != "Yes":
            pts_seq.append({})
            img_keys.append("")
            active_mask.append(False)
            continue
        pts_seq.append(normalize_pts(v.get("pts", {})))
        img_keys.append(v.get("img_key", "") or "")
        active_mask.append(True)

    # 2) elbow angle 시계열 계산
    angles: List[Optional[float]] = []
    for pts in pts_seq:
        if "RShoulder" in pts and "RElbow" in pts and "RWrist" in pts:
            angles.append(angle_deg(pts["RShoulder"], pts["RElbow"], pts["RWrist"]))
        else:
            angles.append(None)

    # 3) 스무딩 + 1차/2차 차분 (fps 없으면 프레임 단위)
    ang_s = moving_average(angles, w=MA_WINDOW)

    omega: List[Optional[float]] = [None] * len(ang_s)  # Δangle
    alpha: List[Optional[float]] = [None] * len(ang_s)  # Δ²angle

    for i in range(1, len(ang_s)):
        if ang_s[i] is not None and ang_s[i - 1] is not None:
            omega[i] = ang_s[i] - ang_s[i - 1]
    for i in range(2, len(ang_s)):
        if omega[i] is not None and omega[i - 1] is not None:
            alpha[i] = omega[i] - omega[i - 1]

    # 4) ref(기준 자세) = 첫 open 프레임(없으면 0)
    ref_idx = 0
    tmp = PhaseState()
    for i in range(len(ang_s)):
        ph = classify_phase(ang_s[i], omega[i], tmp)
        tmp.phase = ph
        if ph == "open":
            ref_idx = i
            break
    ref_pts = pts_seq[ref_idx] if pts_seq[ref_idx] else pts_seq[0]

    # 5) 프레임 라벨 + rep 요약 집계
    state = PhaseState()
    frame_rows = []

    rep_map: Dict[int, RepSummary] = {}
    current_rep_id: int = 0
    in_rep: bool = False          # close를 찍고 open 복귀하기 전까지를 “rep 진행중”으로 볼지

    # rep 진행용 임시 변수
    ongoing_rep: Optional[RepSummary] = None

    for i in range(len(frames)):
        ph = classify_phase(ang_s[i], omega[i], state)
        prev_phase = state.phase
        prev_rep_id = state.rep_id

        update_rep(state, ph)
        rep_id = state.rep_id  # 방식 B에선 open 복귀 시점에 증가함

        # features & flags
        feats = compute_features_for_frame(pts_seq[i], ref_pts)
        flags = compute_quality_flags_from_features(feats, ph)

        # 프레임 row
        frame_rows.append({
            "frame_idx": i,
            "img_key": img_keys[i],
            "active": int(active_mask[i]),
            "elbow_angle_deg": "" if ang_s[i] is None else round(ang_s[i], 3),

            "phase": ph,
            "rep_id": rep_id,

            # 5종 피드백 feature
            "elbow_drift_ratio": "" if feats["elbow_drift_ratio"] is None else round(feats["elbow_drift_ratio"], 4),
            "shoulder_hike_ratio": "" if feats["shoulder_hike_ratio"] is None else round(feats["shoulder_hike_ratio"], 4),
            "upper_arm_swing_angle": "" if feats["upper_arm_swing_angle"] is None else round(feats["upper_arm_swing_angle"], 3),
            "wrist_angle_deg": "" if feats["wrist_angle"] is None else round(feats["wrist_angle"], 3),
            "spine_tilt": "" if feats["spine_tilt"] is None else round(feats["spine_tilt"], 4),
            "torso_sway_ratio": "" if feats["torso_sway_ratio"] is None else round(feats["torso_sway_ratio"], 4),
            "omega_dangle": "" if omega[i] is None else round(omega[i], 4),
            "alpha_ddangle": "" if alpha[i] is None else round(alpha[i], 4),

            # flags
            "elbow_fixed": "" if flags["elbow_fixed"] is None else int(flags["elbow_fixed"]),
            "wrist_neutral": "" if flags["wrist_neutral"] is None else int(flags["wrist_neutral"]),
            "spine_neutral": "" if flags["spine_neutral"] is None else int(flags["spine_neutral"]),
            "no_shrug": "" if flags["no_shrug"] is None else int(flags["no_shrug"]),
        })

        # ---- rep 요약 로직(방식 B) ----
        # rep은 "open -> close -> open" 한 사이클로 보고,
        # close를 찍는 순간 rep '진행 시작', open으로 복귀하는 순간 rep '완료' & rep_id +1
        # 즉 rep_map에는 "완료된 rep"만 저장한다.

        # close 진입(edge) → rep 시작
        if ph == "close" and prev_phase != "close" and ongoing_rep is None:
            ongoing_rep = RepSummary(rep_id=rep_id + 1)  # 아직 rep_id는 증가 전이므로, 완료될 rep_id는 현재+1
            ongoing_rep.start_frame = i
            ongoing_rep.close_frame = i

        # rep 진행 중이면 통계 누적
        if ongoing_rep is not None:
            ongoing_rep.max_ext = upd_max(ongoing_rep.max_ext, feats["elbow_angle"])
            ongoing_rep.max_flex = upd_min(ongoing_rep.max_flex, feats["elbow_angle"])

            ongoing_rep.elbow_drift_max = upd_max(ongoing_rep.elbow_drift_max, feats["elbow_drift_ratio"])
            ongoing_rep.shoulder_hike_max = upd_max(ongoing_rep.shoulder_hike_max, feats["shoulder_hike_ratio"])
            ongoing_rep.wrist_angle_min = upd_min(ongoing_rep.wrist_angle_min, feats["wrist_angle"])
            ongoing_rep.torso_sway_max = upd_max(ongoing_rep.torso_sway_max, feats["torso_sway_ratio"])

            if omega[i] is not None:
                ongoing_rep.max_abs_omega = upd_max(ongoing_rep.max_abs_omega, abs(omega[i]))
            if alpha[i] is not None:
                ongoing_rep.max_abs_alpha = upd_max(ongoing_rep.max_abs_alpha, abs(alpha[i]))

        # open 복귀(edge) + close를 이미 찍은 상태 → rep 완료(이 시점에서 state.rep_id가 증가했음)
        if ph == "open" and prev_phase != "open" and (rep_id > prev_rep_id):
            if ongoing_rep is not None:
                ongoing_rep.end_frame = i  # rep 완료 프레임
                # ROM 판정
                if ongoing_rep.max_flex is not None and ongoing_rep.max_ext is not None:
                    rom_bad = (ongoing_rep.max_flex > ROM_MAX_FLEX_BAD) or (ongoing_rep.max_ext < ROM_MAX_EXT_BAD)
                    ongoing_rep.rom_ok = (not rom_bad)

                # cheating 판정(초기값)
                if ongoing_rep.max_abs_alpha is not None:
                    ongoing_rep.cheating_ok = (ongoing_rep.max_abs_alpha < CHEATING_ALPHA_MAX)

                rep_map[ongoing_rep.rep_id] = ongoing_rep
                ongoing_rep = None

    # 6) rep csv rows
    rep_rows = []
    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        rep_rows.append({
            "rep_id": r.rep_id,
            "start_frame": "" if r.start_frame is None else r.start_frame,
            "close_frame": "" if r.close_frame is None else r.close_frame,
            "end_frame": "" if r.end_frame is None else r.end_frame,

            "max_ext_deg": "" if r.max_ext is None else round(r.max_ext, 3),
            "max_flex_deg": "" if r.max_flex is None else round(r.max_flex, 3),

            "elbow_drift_max": "" if r.elbow_drift_max is None else round(r.elbow_drift_max, 4),
            "shoulder_hike_max": "" if r.shoulder_hike_max is None else round(r.shoulder_hike_max, 4),
            "wrist_angle_min_deg": "" if r.wrist_angle_min is None else round(r.wrist_angle_min, 3),
            "torso_sway_max": "" if r.torso_sway_max is None else round(r.torso_sway_max, 4),

            "max_abs_omega": "" if r.max_abs_omega is None else round(r.max_abs_omega, 4),
            "max_abs_alpha": "" if r.max_abs_alpha is None else round(r.max_abs_alpha, 4),

            "rom_ok": "" if r.rom_ok is None else int(r.rom_ok),
            "cheating_ok": "" if r.cheating_ok is None else int(r.cheating_ok),
        })

    # 7) 저장
    frame_fields = list(frame_rows[0].keys())
    with open(out_frame_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=frame_fields)
        w.writeheader()
        w.writerows(frame_rows)

    rep_fields = list(rep_rows[0].keys()) if rep_rows else [
        "rep_id","start_frame","close_frame","end_frame","max_ext_deg","max_flex_deg",
        "elbow_drift_max","shoulder_hike_max","wrist_angle_min_deg","torso_sway_max",
        "max_abs_omega","max_abs_alpha","rom_ok","cheating_ok"
    ]
    with open(out_rep_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rep_fields)
        w.writeheader()
        w.writerows(rep_rows)

    print(f"[OK] Saved frame labels: {out_frame_csv}")
    print(f"[OK] Saved rep summary : {out_rep_csv}")
    print(f"[INFO] view={view_key}, ref_idx={ref_idx} (open 기준 프레임)")
    if not rep_rows:
        print("[WARN] rep_summary가 비었습니다. close->open 복귀 사이클이 감지되지 않았을 수 있습니다.")
        print("       START/END 임계값을 데이터에 맞게 조정하거나, phase 분포를 확인하세요.")


# =============================
# 7) 실행부: 출력 파일명 자동 생성 지원
# =============================
if __name__ == "__main__":
    import sys
    if len(sys.argv) < 2:
        print("Usage: python label_curl_view2.py <input_json> [out_frame_csv] [out_rep_csv]")
        print("Example: python label_curl_view2.py seq.json labels_view2_rightarm.csv rep_summary_view2_rightarm.csv")
        sys.exit(1)

    input_json = sys.argv[1]
    base = os.path.splitext(os.path.basename(input_json))[0]

    # 출력 디렉터리: 스크립트와 같은 위치의 file_csv/
    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    out_frame = sys.argv[2] if len(sys.argv) >= 3 else os.path.join(out_dir, f"labels_{base}_view2.csv")
    out_rep   = sys.argv[3] if len(sys.argv) >= 4 else os.path.join(out_dir, f"rep_{base}_view2.csv")

    main(input_json, out_frame, out_rep, view_key=VIEW_KEY)
