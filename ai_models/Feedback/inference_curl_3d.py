"""
하이브리드 추론: 이상 탐지(Isolation Forest) + 규칙 기반 피드백

입력: 3D JSON 파일 1개
출력:
  - 프레임별 labels CSV (기존 규칙 플래그 + anomaly_score + is_anomaly)
  - rep별 summary CSV (기존 + anomaly_ratio)
  - 콘솔에 한국어 피드백 출력

사용법:
  python inference_curl_3d.py <input_3d.json>
"""
import json
import math
import csv
import os
import sys
import numpy as np
import joblib

from label_curl_3d import (
    normalize_pts, angle_3d, dist3,
    classify_phase, count_reps,
    compute_features, compute_flags, build_rep_summaries,
    SIDE, EXTENDED_THRESH, CURLED_THRESH,
    ELBOW_DRIFT_MAX, SHOULDER_HIKE_MAX, WRIST_NEUTRAL_MIN, SPINE_TILT_MAX,
    ROM_MAX_FLEX_BAD, ROM_MAX_EXT_BAD,
)

PREFIX = "R" if SIDE == "Right" else "L"

FEATURE_COLS = [
    "elbow_angle",
    "elbow_drift",
    "shoulder_hike",
    "upper_arm_swing_angle",
    "wrist_angle",
    "spine_tilt",
    "torso_sway",
]


# =============================
# 모델 로드
# =============================
def load_models(model_dir: str):
    models = {}
    scalers = {}
    for phase in ["EXT", "CURL", "MID"]:
        mp = os.path.join(model_dir, f"anomaly_{phase}.pkl")
        sp = os.path.join(model_dir, f"scaler_{phase}.pkl")
        if os.path.exists(mp) and os.path.exists(sp):
            models[phase] = joblib.load(mp)
            scalers[phase] = joblib.load(sp)
    return models, scalers


def anomaly_predict(models, scalers, phase: str, feat_dict: dict):
    """
    Returns (anomaly_score, is_anomaly)
    anomaly_score: 낮을수록 이상 (음수=이상, 양수=정상)
    is_anomaly: bool
    """
    if phase not in models:
        return None, None

    vals = []
    for col in FEATURE_COLS:
        v = feat_dict.get(col)
        if v is None:
            return None, None
        vals.append(float(v))

    X = np.array([vals])
    X_scaled = scalers[phase].transform(X)
    score = models[phase].decision_function(X_scaled)[0]
    pred = models[phase].predict(X_scaled)[0]
    return round(float(score), 4), (pred == -1)


# =============================
# 한국어 피드백 생성
# =============================
def generate_feedback(rep_summaries, all_feats, all_flags, all_anomaly, phases, rep_ids):
    """rep별 한국어 피드백 문자열 리스트"""
    feedback_lines = []

    total_reps = max(rep_ids) if rep_ids else 0
    feedback_lines.append(f"총 {total_reps}회 반복 감지")
    feedback_lines.append("")

    for rid, r in sorted(rep_summaries.items()):
        msgs = []
        msgs.append(f"[Rep {rid}] 각도 범위: {r.min_angle:.0f}° ~ {r.max_angle:.0f}°")

        # ROM
        if r.rom_ok is False:
            if r.min_angle and r.min_angle > ROM_MAX_FLEX_BAD:
                msgs.append(f"  - 수축 부족: 최소 {r.min_angle:.0f}° (목표: {ROM_MAX_FLEX_BAD:.0f}° 이하)")
            if r.max_angle and r.max_angle < ROM_MAX_EXT_BAD:
                msgs.append(f"  - 이완 부족: 최대 {r.max_angle:.0f}° (목표: {ROM_MAX_EXT_BAD:.0f}° 이상)")

        # 규칙 기반 플래그
        if r.elbow_drift_max and r.elbow_drift_max > ELBOW_DRIFT_MAX:
            msgs.append(f"  - 팔꿈치가 움직입니다 (drift: {r.elbow_drift_max:.1f}, 허용: {ELBOW_DRIFT_MAX:.1f})")
        if r.shoulder_hike_max and r.shoulder_hike_max > SHOULDER_HIKE_MAX:
            msgs.append(f"  - 어깨가 올라갑니다 (hike: {r.shoulder_hike_max:.1f}, 허용: {SHOULDER_HIKE_MAX:.1f})")

        # 이상 탐지 기반
        rep_frames = [i for i, rid2 in enumerate(rep_ids) if rid2 == rid]
        anomaly_count = sum(1 for i in rep_frames if all_anomaly[i][1] is True)
        anomaly_ratio = anomaly_count / len(rep_frames) if rep_frames else 0

        if anomaly_ratio > 0.3:
            msgs.append(f"  - 비정상 자세 감지 (이상 프레임: {anomaly_count}/{len(rep_frames)}, {anomaly_ratio*100:.0f}%)")

        if len(msgs) == 1:
            msgs.append("  정상")

        feedback_lines.extend(msgs)
        feedback_lines.append("")

    return feedback_lines


# =============================
# 메인
# =============================
def main(input_json: str, out_frame_csv: str, out_rep_csv: str):
    # 모델 로드
    script_dir = os.path.dirname(os.path.abspath(__file__))
    model_dir = os.path.join(script_dir, "models")
    models, scalers = load_models(model_dir)
    if not models:
        print("[WARN] No anomaly models found. Running rule-based only.")

    # JSON 로드
    with open(input_json, "r", encoding="utf-8") as f:
        data = json.load(f)

    frames = data.get("frames", [])
    if not frames:
        raise ValueError("frames가 비어있습니다.")

    # 1) pts, angles, phases, reps
    pts_seq = [normalize_pts(fr.get("pts", {})) for fr in frames]

    S, E, W = PREFIX + "Shoulder", PREFIX + "Elbow", PREFIX + "Wrist"
    angles = []
    for pts in pts_seq:
        if S in pts and E in pts and W in pts:
            angles.append(angle_3d(pts[S], pts[E], pts[W]))
        else:
            angles.append(None)

    phases = [classify_phase(a) for a in angles]
    rep_ids = count_reps(phases)

    # 2) ref 자세
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "EXT":
            ref_idx = i
            break
    ref_pts = pts_seq[ref_idx]

    # 3) 프레임별 features, flags, anomaly
    all_feats = []
    all_flags = []
    all_anomaly = []  # (score, is_anomaly)

    for i in range(len(frames)):
        feats = compute_features(pts_seq[i], ref_pts, side=PREFIX)
        flags = compute_flags(feats, phases[i])
        all_feats.append(feats)
        all_flags.append(flags)

        # anomaly
        feat_dict = {
            "elbow_angle": angles[i],
            "elbow_drift": feats["elbow_drift"],
            "shoulder_hike": feats["shoulder_hike"],
            "upper_arm_swing_angle": feats["upper_arm_swing_angle"],
            "wrist_angle": feats["wrist_angle"],
            "spine_tilt": feats["spine_tilt"],
            "torso_sway": feats["torso_sway"],
        }
        score, is_anom = anomaly_predict(models, scalers, phases[i], feat_dict)
        all_anomaly.append((score, is_anom))

    # 4) rep summary
    rep_map = build_rep_summaries(rep_ids, angles, all_feats)

    # 5) frame CSV
    frame_rows = []
    for i in range(len(frames)):
        fe = all_feats[i]
        fl = all_flags[i]
        sc, ia = all_anomaly[i]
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
            "anomaly_score": "" if sc is None else sc,
            "is_anomaly": "" if ia is None else int(ia),
        })

    frame_fields = list(frame_rows[0].keys())
    with open(out_frame_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=frame_fields)
        w.writeheader()
        w.writerows(frame_rows)

    # 6) rep CSV
    rep_rows = []
    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        rep_frames = [i for i, rid2 in enumerate(rep_ids) if rid2 == rid]
        anomaly_count = sum(1 for i in rep_frames if all_anomaly[i][1] is True)
        anomaly_ratio = anomaly_count / len(rep_frames) if rep_frames else 0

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
            "anomaly_ratio": round(anomaly_ratio, 3),
        })

    rep_fields = list(rep_rows[0].keys()) if rep_rows else [
        "rep_id", "frame_count", "min_angle", "max_angle",
        "elbow_drift_max", "shoulder_hike_max", "wrist_angle_min", "torso_sway_max",
        "rom_ok", "anomaly_ratio",
    ]
    with open(out_rep_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rep_fields)
        w.writeheader()
        w.writerows(rep_rows)

    print(f"[OK] Frame labels: {out_frame_csv}")
    print(f"[OK] Rep summary : {out_rep_csv}")

    # 7) 한국어 피드백 출력
    print("\n" + "="*50)
    print("  덤벨 컬 자세 피드백")
    print("="*50)
    fb = generate_feedback(rep_map, all_feats, all_flags, all_anomaly, phases, rep_ids)
    for line in fb:
        print(line)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python inference_curl_3d.py <input_3d.json>")
        sys.exit(1)

    input_json = sys.argv[1]
    base = os.path.splitext(os.path.basename(input_json))[0]

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    out_frame = os.path.join(out_dir, f"labels_{base}_hybrid.csv")
    out_rep = os.path.join(out_dir, f"rep_{base}_hybrid.csv")

    main(input_json, out_frame, out_rep)
