"""
Side Lunge 하이브리드 추론: Rule-based 피드백 + Isolation Forest 이상 탐지.
입력: Subject의 SideLunges 폴더 경로
출력: labels_{name}_hybrid.csv, rep_{name}_hybrid.csv
"""

import os
import sys
import csv
import math
import pickle
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from label_side_lunge_3d import (
    J, angle_3d, detect_lunge_direction, classify_phase,
    compute_features, compute_flags, count_reps,
    build_rep_summaries, load_subject_sequence,
    FORWARD_LEAN_MAX, KNEE_OVER_TOE_MAX, PELVIS_LEVEL_MAX,
    OPPOSITE_KNEE_BEND, HEEL_LIFT_MAX, ROM_BOTTOM_BAD,
)

FEATURE_COLS = [
    "knee_angle_moving",
    "knee_angle_opposite",
    "forward_lean",
    "knee_over_toe",
    "pelvis_level",
    "weight_shift",
    "heel_lift",
    "opposite_knee_bend",
]

FEEDBACK_TEMPLATES = {
    "forward_lean": "상체가 과도하게 기울어졌습니다. 가슴을 들고 코어에 힘을 주세요.",
    "knee_over_toe": "무릎이 발끝을 넘어갔습니다. 엉덩이를 뒤로 빼며 앉으세요.",
    "pelvis_level": "골반이 기울어졌습니다. 코어를 이용해 골반을 수평으로 유지하세요.",
    "opposite_leg_straight": "반대쪽 다리가 구부러졌습니다. 반대쪽 다리를 곧게 펴세요.",
    "heel_grounded": "뒤꿈치가 들렸습니다. 발바닥 전체를 바닥에 유지하세요.",
    "rom_bad": "런지 깊이가 부족합니다. 무릎을 좀 더 구부려 90도에 가깝게 하세요.",
}


def load_models(models_dir: str):
    """Phase별 모델 및 스케일러 로드"""
    models = {}
    for phase in ["START", "BOTTOM", "MID"]:
        model_path = os.path.join(models_dir, f"anomaly_{phase}.pkl")
        scaler_path = os.path.join(models_dir, f"scaler_{phase}.pkl")
        if os.path.exists(model_path) and os.path.exists(scaler_path):
            with open(model_path, "rb") as f:
                model = pickle.load(f)
            with open(scaler_path, "rb") as f:
                scaler = pickle.load(f)
            models[phase] = (model, scaler)
        else:
            print(f"[WARN] Model not found for phase {phase}")
    return models


def run_anomaly_detection(feats_dict: dict, phase: str, models: dict):
    """단일 프레임에 대한 이상 탐지"""
    if phase not in models:
        return None, None

    model, scaler = models[phase]

    # 특성 벡터 구성
    feat_values = []
    for col in FEATURE_COLS:
        v = feats_dict.get(col)
        if v is None or (isinstance(v, float) and math.isnan(v)):
            return None, None
        feat_values.append(float(v))

    X = pd.DataFrame([feat_values], columns=FEATURE_COLS)
    X_scaled = scaler.transform(X)

    score = model.score_samples(X_scaled)[0]
    pred = model.predict(X_scaled)[0]
    is_anomaly = (pred == -1)

    return float(score), bool(is_anomaly)


def generate_feedback(feats: dict, flags: dict, phase: str, is_anomaly: bool) -> list:
    """Rule-based + anomaly 기반 피드백 생성"""
    feedback = []

    if phase in ("BOTTOM", "MID"):
        if flags.get("torso_upright") is False:
            feedback.append(FEEDBACK_TEMPLATES["forward_lean"])
        if flags.get("knee_safe") is False:
            feedback.append(FEEDBACK_TEMPLATES["knee_over_toe"])

    if flags.get("pelvis_stable") is False:
        feedback.append(FEEDBACK_TEMPLATES["pelvis_level"])

    if phase == "BOTTOM":
        if flags.get("opposite_leg_straight") is False:
            feedback.append(FEEDBACK_TEMPLATES["opposite_leg_straight"])
        if flags.get("heel_grounded") is False:
            feedback.append(FEEDBACK_TEMPLATES["heel_grounded"])

    if is_anomaly and not feedback:
        feedback.append("이상 탐지: 자세가 일반적인 패턴과 다릅니다. 자세를 확인하세요.")

    return feedback


def main(subject_path: str, out_frame_csv: str, out_rep_csv: str):
    """하이브리드 추론 메인"""
    script_dir = os.path.dirname(os.path.abspath(__file__))
    models_dir = os.path.join(script_dir, "models")
    models = load_models(models_dir)

    # 시퀀스 로드
    frame_dirs = sorted(
        [d for d in os.listdir(subject_path) if d.isdigit()],
        key=int
    )
    sequence = load_subject_sequence(subject_path)
    N = sequence.shape[0]
    print(f"[INFO] Loaded {N} frames from {subject_path}")

    # 분석
    directions = []
    knee_angles_m = []
    knee_angles_o = []

    for i in range(N):
        d = detect_lunge_direction(sequence[i])
        directions.append(d)

        if d == "LEFT":
            hm, km, am = J.L_HIP, J.L_KNEE, J.L_ANKLE
            ho, ko, ao = J.R_HIP, J.R_KNEE, J.R_ANKLE
        elif d == "RIGHT":
            hm, km, am = J.R_HIP, J.R_KNEE, J.R_ANKLE
            ho, ko, ao = J.L_HIP, J.L_KNEE, J.L_ANKLE
        else:
            hm, km, am = J.L_HIP, J.L_KNEE, J.L_ANKLE
            ho, ko, ao = J.R_HIP, J.R_KNEE, J.R_ANKLE

        knee_angles_m.append(angle_3d(sequence[i][hm], sequence[i][km], sequence[i][am]))
        knee_angles_o.append(angle_3d(sequence[i][ho], sequence[i][ko], sequence[i][ao]))

    phases = [classify_phase(knee_angles_m[i], knee_angles_o[i]) for i in range(N)]
    rep_ids = count_reps(phases)

    # 기준 자세
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "START":
            ref_idx = i
            break
    ref_frame = sequence[ref_idx]

    # 프레임별 분석
    frame_rows = []
    all_feats = []
    for i in range(N):
        feats = compute_features(sequence[i], ref_frame, directions[i])
        flags = compute_flags(feats, phases[i])
        all_feats.append(feats)

        # 이상 탐지
        anomaly_score, is_anomaly = run_anomaly_detection(feats, phases[i], models)

        # 피드백 생성
        feedback = generate_feedback(feats, flags, phases[i], is_anomaly or False)

        def fmt(v):
            if v is None: return ""
            if isinstance(v, float) and math.isnan(v): return ""
            return round(v, 4)

        frame_rows.append({
            "frame_id": frame_dirs[i],
            "direction": directions[i],
            "knee_angle_moving": fmt(knee_angles_m[i]),
            "knee_angle_opposite": fmt(knee_angles_o[i]),
            "phase": phases[i],
            "rep_id": rep_ids[i],
            "forward_lean": fmt(feats["forward_lean"]),
            "knee_over_toe": fmt(feats["knee_over_toe"]),
            "pelvis_level": fmt(feats["pelvis_level"]),
            "weight_shift": fmt(feats["weight_shift"]),
            "heel_lift": fmt(feats["heel_lift"]),
            "opposite_knee_bend": fmt(feats["opposite_knee_bend"]),
            "anomaly_score": fmt(anomaly_score),
            "is_anomaly": "" if is_anomaly is None else int(is_anomaly),
            "feedback": " | ".join(feedback) if feedback else "",
        })

    # Rep 요약
    rep_map = build_rep_summaries(rep_ids, knee_angles_m, all_feats, directions)

    rep_rows = []
    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        # Rep 피드백 집계
        rep_feedbacks = set()
        rep_anomalies = 0
        for i in r.frames:
            if frame_rows[i]["feedback"]:
                for fb in frame_rows[i]["feedback"].split(" | "):
                    rep_feedbacks.add(fb)
            if frame_rows[i]["is_anomaly"] == 1:
                rep_anomalies += 1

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
            "anomaly_frames": rep_anomalies,
            "feedback": " | ".join(sorted(rep_feedbacks)) if rep_feedbacks else "",
        })

    # CSV 저장
    if frame_rows:
        fields = list(frame_rows[0].keys())
        with open(out_frame_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(frame_rows)

    rep_fields = list(rep_rows[0].keys()) if rep_rows else []
    if rep_rows:
        with open(out_rep_csv, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=rep_fields)
            w.writeheader()
            w.writerows(rep_rows)

    print(f"[OK] Frame labels: {out_frame_csv}")
    print(f"[OK] Rep summary : {out_rep_csv}")
    print(f"[INFO] total_reps={len(rep_map)}")

    for rid in sorted(rep_map.keys()):
        r = rep_map[rid]
        row = [rr for rr in rep_rows if rr["rep_id"] == rid][0]
        fb = row["feedback"][:60] + "..." if len(row["feedback"]) > 60 else row["feedback"]
        print(f"  Rep {rid}: {r.direction}, knee=[{r.min_knee_angle:.0f}-{r.max_knee_angle:.0f}], "
              f"anomalies={row['anomaly_frames']}, feedback={fb}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python inference_side_lunge_3d.py <subject_sidelunges_path>")
        sys.exit(1)

    subject_path = sys.argv[1]
    base_name = os.path.basename(os.path.dirname(subject_path)) + "_SideLunge"

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    out_frame = os.path.join(out_dir, f"labels_{base_name}_hybrid.csv")
    out_rep = os.path.join(out_dir, f"rep_{base_name}_hybrid.csv")

    main(subject_path, out_frame, out_rep)
