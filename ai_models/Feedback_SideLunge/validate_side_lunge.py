"""
Side Lunge 모델 검증 스크립트.

val 데이터셋으로 검증:
  1. 이상 탐지 모델 anomaly 비율 (train contamination=0.05 대비)
  2. 점수 분포 통계
  3. Rep 감지 안정성
  4. 위상별 anomaly score 분포

Usage:
  python validate_side_lunge.py
"""
import os
import sys
import math
import json
import numpy as np
import pandas as pd

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, os.path.join(PARENT_DIR, "scores"))

from label_side_lunge_3d import (
    J, angle_3d, detect_lunge_direction, classify_phase,
    compute_features, compute_flags, count_reps,
    load_subject_sequence, build_rep_summaries,
    STANDING_THRESH, ROM_BOTTOM_BAD,
)
from inference_side_lunge_3d import (
    load_models, run_anomaly_detection, FEATURE_COLS,
)
from engine import load_profile, score_rep, score_set, calc_calories


def analyze_subject(subject_path, models, profile):
    """한 Subject의 SideLunges 분석"""
    sequence = load_subject_sequence(subject_path)
    N = sequence.shape[0]

    frame_dirs = sorted(
        [d for d in os.listdir(subject_path) if d.isdigit()],
        key=int
    )

    # 방향 + 무릎 각도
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
    all_feats = []
    anomaly_results = {"total": 0, "anomaly": 0, "by_phase": {}}
    phase_scores = {"START": [], "BOTTOM": [], "MID": []}

    for i in range(N):
        feats = compute_features(sequence[i], ref_frame, directions[i])
        feats["knee_angle_moving"] = float(knee_angles_m[i])
        feats["knee_angle_opposite"] = float(knee_angles_o[i])
        for k, v in feats.items():
            if hasattr(v, 'item'):
                feats[k] = v.item()
        all_feats.append(feats)

        # 이상 탐지
        a_score, is_anomaly = run_anomaly_detection(feats, phases[i], models)
        if a_score is not None:
            anomaly_results["total"] += 1
            if is_anomaly:
                anomaly_results["anomaly"] += 1
            phase = phases[i]
            if phase not in anomaly_results["by_phase"]:
                anomaly_results["by_phase"][phase] = {"total": 0, "anomaly": 0, "scores": []}
            anomaly_results["by_phase"][phase]["total"] += 1
            if is_anomaly:
                anomaly_results["by_phase"][phase]["anomaly"] += 1
            anomaly_results["by_phase"][phase]["scores"].append(a_score)

    # Rep별 점수
    rep_groups = {}
    for i in range(len(all_feats)):
        rid = rep_ids[i]
        if rid == 0:
            continue
        if rid not in rep_groups:
            rep_groups[rid] = {"feats": [], "phases": [], "angles": [], "direction": "UNKNOWN"}
        rep_groups[rid]["feats"].append(all_feats[i])
        rep_groups[rid]["phases"].append(phases[i])
        rep_groups[rid]["angles"].append(knee_angles_m[i])
        if directions[i] not in ("NEUTRAL", "UNKNOWN"):
            rep_groups[rid]["direction"] = directions[i]

    rep_results = []
    for rid in sorted(rep_groups.keys()):
        rg = rep_groups[rid]
        valid_angles = [a for a in rg["angles"] if not math.isnan(a)]
        mn = min(valid_angles) if valid_angles else None
        mx = max(valid_angles) if valid_angles else None
        result = score_rep(rg["feats"], rg["phases"], profile, min_angle=mn, max_angle=mx)
        result["rep_id"] = rid
        rep_results.append(result)

    set_result = score_set(rep_results) if rep_results else None

    return {
        "n_frames": N,
        "n_reps": len(rep_groups),
        "phases": phases,
        "anomaly": anomaly_results,
        "rep_results": rep_results,
        "set_result": set_result,
    }


def main():
    val_root = os.path.join(PARENT_DIR, "MIADatasetOfficial", "val")
    models_dir = os.path.join(SCRIPT_DIR, "models")
    profile_path = os.path.join(PARENT_DIR, "scores", "profiles", "side_lunge.json")

    models = load_models(models_dir)
    profile = load_profile(profile_path)

    subjects = sorted([d for d in os.listdir(val_root) if d.startswith("Subject")])

    all_scores = []
    all_reps = 0
    total_frames = 0
    total_anomaly = 0
    total_evaluated = 0
    phase_anomaly = {"START": {"total": 0, "anomaly": 0, "scores": []},
                     "BOTTOM": {"total": 0, "anomaly": 0, "scores": []},
                     "MID": {"total": 0, "anomaly": 0, "scores": []}}
    phase_counts = {"START": 0, "BOTTOM": 0, "MID": 0}
    slot_penalties_sum = {}

    print("=" * 65)
    print("  Side Lunge 모델 검증 (val 데이터셋)")
    print("=" * 65)
    print()

    for subj in subjects:
        sl_path = os.path.join(val_root, subj, "SideLunges")
        if not os.path.exists(sl_path):
            continue

        result = analyze_subject(sl_path, models, profile)
        total_frames += result["n_frames"]
        all_reps += result["n_reps"]

        # 위상 분포
        for ph in result["phases"]:
            if ph in phase_counts:
                phase_counts[ph] += 1

        # Anomaly 집계
        total_evaluated += result["anomaly"]["total"]
        total_anomaly += result["anomaly"]["anomaly"]
        for ph, data in result["anomaly"]["by_phase"].items():
            if ph in phase_anomaly:
                phase_anomaly[ph]["total"] += data["total"]
                phase_anomaly[ph]["anomaly"] += data["anomaly"]
                phase_anomaly[ph]["scores"].extend(data["scores"])

        # 점수 집계
        for r in result["rep_results"]:
            all_scores.append(r["score"])
            for sd in r["slot_details"]:
                key = sd["label"]
                slot_penalties_sum[key] = slot_penalties_sum.get(key, 0) + sd["penalty"]

        set_score = result["set_result"]["set_score"] if result["set_result"] else "-"
        print(f"  {subj}: {result['n_frames']}프레임, {result['n_reps']}reps, "
              f"세트점수={set_score}, "
              f"anomaly={result['anomaly']['anomaly']}/{result['anomaly']['total']}")

    print()
    print("-" * 65)
    print("  [1] 기본 통계")
    print("-" * 65)
    print(f"  총 프레임: {total_frames}")
    print(f"  총 Rep: {all_reps}")
    print(f"  위상 분포: START={phase_counts['START']} ({phase_counts['START']/total_frames*100:.1f}%), "
          f"MID={phase_counts['MID']} ({phase_counts['MID']/total_frames*100:.1f}%), "
          f"BOTTOM={phase_counts['BOTTOM']} ({phase_counts['BOTTOM']/total_frames*100:.1f}%)")

    print()
    print("-" * 65)
    print("  [2] 이상 탐지 모델 검증")
    print("-" * 65)
    anomaly_rate = total_anomaly / total_evaluated * 100 if total_evaluated > 0 else 0
    print(f"  전체 anomaly 비율: {total_anomaly}/{total_evaluated} = {anomaly_rate:.1f}%")
    print(f"  (train contamination=5.0% 대비)")
    print()

    for ph in ["START", "BOTTOM", "MID"]:
        pa = phase_anomaly[ph]
        if pa["total"] > 0:
            rate = pa["anomaly"] / pa["total"] * 100
            scores = pa["scores"]
            mean_s = np.mean(scores) if scores else 0
            std_s = np.std(scores) if scores else 0
            print(f"  {ph:6s}: anomaly {pa['anomaly']:3d}/{pa['total']:3d} ({rate:5.1f}%), "
                  f"score mean={mean_s:.3f}, std={std_s:.3f}")
        else:
            print(f"  {ph:6s}: 데이터 없음")

    print()
    print("-" * 65)
    print("  [3] 점수 분포")
    print("-" * 65)
    if all_scores:
        scores_arr = np.array(all_scores)
        print(f"  Rep 수: {len(all_scores)}")
        print(f"  평균: {scores_arr.mean():.1f}")
        print(f"  표준편차: {scores_arr.std():.1f}")
        print(f"  최소: {scores_arr.min():.1f}")
        print(f"  최대: {scores_arr.max():.1f}")
        print(f"  중앙값: {np.median(scores_arr):.1f}")
        print(f"  25%: {np.percentile(scores_arr, 25):.1f}")
        print(f"  75%: {np.percentile(scores_arr, 75):.1f}")
        print()

        # 점수 구간별 분포
        bins = [(90, 100, "우수(90~100)"), (80, 90, "양호(80~90)"),
                (70, 80, "보통(70~80)"), (60, 70, "미흡(60~70)"),
                (30, 60, "부족(30~60)")]
        print("  점수 구간 분포:")
        for lo, hi, label in bins:
            count = np.sum((scores_arr >= lo) & (scores_arr <= hi))
            pct = count / len(scores_arr) * 100
            bar = "#" * int(pct / 2)
            print(f"    {label:12s}: {count:3d} ({pct:5.1f}%) {bar}")
    else:
        print("  점수 데이터 없음")

    print()
    print("-" * 65)
    print("  [4] 슬롯별 감점 분석")
    print("-" * 65)
    if slot_penalties_sum:
        total_pen = sum(slot_penalties_sum.values())
        for label, pen in sorted(slot_penalties_sum.items(), key=lambda x: -x[1]):
            pct = pen / total_pen * 100 if total_pen > 0 else 0
            print(f"    {label:16s}: 총 감점 {pen:6.1f} ({pct:5.1f}%)")

    print()
    print("-" * 65)
    print("  [5] Train vs Val 비교")
    print("-" * 65)
    print(f"  {'':20s} {'Train':>10s} {'Val':>10s}")
    print(f"  {'총 프레임':20s} {'1,299':>10s} {total_frames:>10d}")
    print(f"  {'총 Rep':20s} {'-':>10s} {all_reps:>10d}")
    print(f"  {'Anomaly 비율':20s} {'5.0%':>10s} {anomaly_rate:>9.1f}%")
    if all_scores:
        print(f"  {'평균 점수':20s} {'~94':>10s} {scores_arr.mean():>9.1f}")

    print()
    print("=" * 65)


if __name__ == "__main__":
    main()
