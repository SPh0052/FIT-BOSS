"""
Squat 하이브리드 추론: Rule-based 피드백 + Isolation Forest 이상 탐지.
입력: Subject의 Squats 폴더 경로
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
from label_squat_3d import (
    J, angle_3d, get_knee_angles, get_avg_knee_angle,
    classify_phase, classify_phase_with_context,
    compute_features, compute_flags, count_reps_with_context,
    build_rep_summaries, load_subject_sequence,
    FORWARD_LEAN_MAX, BACK_ROUNDING_MIN, BACK_HYPEREXTENSION_MAX,
    HIP_BACK_MAX, HEEL_LIFT_MAX, TOE_LIFT_MAX, KNEE_VALGUS_MIN,
)

FEATURE_COLS = [
    "knee_angle_avg",
    "forward_lean",
    "knee_valgus",
    "knee_over_toe_right",
    "knee_over_toe_left",
    "heel_lift_right",
    "heel_lift_left",
    "asymmetry",
]

FEEDBACK_TEMPLATES = {
    # 1. 상체 과도하게 숙임
    "forward_lean": "과도하게 상체를 앞으로 숙이지 않도록 주의해주세요.",
    # 2. 허리 꺾임 (등 굽음)
    "back_rounded": "허리가 꺾이지 않도록 가슴을 펴고, 코어에 힘을 주세요.",
    # 3. 허리 과신전
    "back_hyperextended": "허리를 세운다고 과도하게 꺾지 마세요.",
    # 4. 엉덩이 과도하게 뒤로
    "hip_too_back": "엉덩이를 너무 뒤로 빼지 말아 주세요.",
    # 5. 발 들림
    "feet_lifted": "발이 지면에서 떨어지지 않도록 해주세요.",
    # 6. 무릎 안쪽 모임 (특히 일어날 때)
    "knee_valgus": "일어날 때 무릎이 안으로 모이지 않도록 해주세요.",
}


def load_models(models_dir: str):
    """Phase별 모델 및 스케일러 로드"""
    models = {}
    for phase in ["READY", "DOWN", "BOTTOM", "UP"]:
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

    # DOWN, BOTTOM, UP 구간에서 체크
    if phase in ("DOWN", "BOTTOM", "UP"):
        # 1. 상체 과도하게 숙임
        if flags.get("torso_upright") is False:
            feedback.append(FEEDBACK_TEMPLATES["forward_lean"])

        # 2. 허리 꺾임 (등 굽음)
        if flags.get("back_not_rounded") is False:
            feedback.append(FEEDBACK_TEMPLATES["back_rounded"])

        # 3. 허리 과신전
        if flags.get("back_not_hyperextended") is False:
            feedback.append(FEEDBACK_TEMPLATES["back_hyperextended"])

        # 4. 엉덩이 과도하게 뒤로
        if flags.get("hip_not_too_back") is False:
            feedback.append(FEEDBACK_TEMPLATES["hip_too_back"])

        # 5. 발 들림
        if flags.get("feet_grounded") is False:
            feedback.append(FEEDBACK_TEMPLATES["feet_lifted"])

    # 6. 무릎 안쪽 모임 - 특히 UP(일어날 때) 구간에서 체크
    if phase in ("UP", "BOTTOM"):
        if flags.get("knee_tracking") is False:
            feedback.append(FEEDBACK_TEMPLATES["knee_valgus"])

    # 이상 탐지되었지만 rule-based 피드백이 없는 경우
    if is_anomaly and not feedback:
        feedback.append("자세가 일반적인 패턴과 다릅니다. 자세를 확인하세요.")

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

    # Phase 분류 (context 활용)
    simple_phases = [classify_phase(a) for a in knee_angles_avg]
    rep_ids, phases = count_reps_with_context(simple_phases, knee_angles_avg)

    # 기준 자세
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "READY":
            ref_idx = i
            break
    ref_frame = sequence[ref_idx]

    # 프레임별 분석
    frame_rows = []
    all_feats = []
    for i in range(N):
        feats = compute_features(sequence[i], ref_frame)
        flags = compute_flags(feats, phases[i])
        all_feats.append(feats)

        # 이상 탐지
        anomaly_score, is_anomaly = run_anomaly_detection(feats, phases[i], models)

        # 피드백 생성
        feedback = generate_feedback(feats, flags, phases[i], is_anomaly or False)

        def fmt(v):
            if v is None:
                return ""
            if isinstance(v, float) and math.isnan(v):
                return ""
            return round(v, 4)

        frame_rows.append({
            "frame_id": frame_dirs[i],
            "knee_angle_right": fmt(knee_angles_right[i]),
            "knee_angle_left": fmt(knee_angles_left[i]),
            "knee_angle_avg": fmt(knee_angles_avg[i]),
            "phase": phases[i],
            "rep_id": rep_ids[i],
            "forward_lean": fmt(feats["forward_lean"]),
            "knee_valgus": fmt(feats["knee_valgus"]),
            "knee_over_toe_right": fmt(feats["knee_over_toe_right"]),
            "knee_over_toe_left": fmt(feats["knee_over_toe_left"]),
            "heel_lift_right": fmt(feats["heel_lift_right"]),
            "heel_lift_left": fmt(feats["heel_lift_left"]),
            "asymmetry": fmt(feats["asymmetry"]),
            "anomaly_score": fmt(anomaly_score),
            "is_anomaly": "" if is_anomaly is None else int(is_anomaly),
            "feedback": " | ".join(feedback) if feedback else "",
        })

    # Rep 요약
    rep_map = build_rep_summaries(rep_ids, knee_angles_avg, all_feats)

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
            "frame_count": len(r.frames),
            "min_knee_angle": "" if r.min_knee_angle is None else round(r.min_knee_angle, 1),
            "max_knee_angle": "" if r.max_knee_angle is None else round(r.max_knee_angle, 1),
            "forward_lean_max": "" if r.forward_lean_max is None else round(r.forward_lean_max, 4),
            "knee_valgus_min": "" if r.knee_valgus_min is None else round(r.knee_valgus_min, 4),
            "knee_over_toe_max": "" if r.knee_over_toe_max is None else round(r.knee_over_toe_max, 4),
            "heel_lift_max": "" if r.heel_lift_max is None else round(r.heel_lift_max, 4),
            "asymmetry_max": "" if r.asymmetry_max is None else round(r.asymmetry_max, 1),
            "depth_ok": "" if r.depth_ok is None else int(r.depth_ok),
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
        print(f"  Rep {rid}: knee=[{r.min_knee_angle:.0f}-{r.max_knee_angle:.0f}], "
              f"anomalies={row['anomaly_frames']}, feedback={fb}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python inference_squat_3d.py <subject_squats_path>")
        sys.exit(1)

    subject_path = sys.argv[1]
    base_name = os.path.basename(os.path.dirname(subject_path)) + "_Squat"

    script_dir = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    out_frame = os.path.join(out_dir, f"labels_{base_name}_hybrid.csv")
    out_rep = os.path.join(out_dir, f"rep_{base_name}_hybrid.csv")

    main(subject_path, out_frame, out_rep)
