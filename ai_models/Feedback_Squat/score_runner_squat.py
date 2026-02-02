"""
Squat 점수 환산 실행 스크립트.

사용법:
  python score_runner_squat.py <subject_squats_path> [--weight 70]

MIADatasetOfficial의 Subject Squats 폴더에서 feature를 추출하고,
공통 engine.py로 점수를 환산한다.
"""
import sys
import os
import json
import math

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PARENT_DIR = os.path.dirname(SCRIPT_DIR)
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, os.path.join(PARENT_DIR, "scores"))

from label_squat_3d import (
    J, angle_3d, get_knee_angles, get_avg_knee_angle,
    classify_phase, compute_features, count_reps_with_context,
    build_rep_summaries, load_subject_sequence,
)
from engine import load_profile, score_rep, score_set, calc_calories


def extract_features_from_npy(subject_path: str):
    """Subject Squats 폴더에서 프레임별 feature, phase, rep_id 추출"""
    frame_dirs = sorted(
        [d for d in os.listdir(subject_path) if d.isdigit()],
        key=int
    )
    sequence = load_subject_sequence(subject_path)
    N = sequence.shape[0]

    # 무릎 각도 계산
    knee_angles_avg = []
    for i in range(N):
        r_knee, l_knee = get_knee_angles(sequence[i])
        if not math.isnan(r_knee) and not math.isnan(l_knee):
            knee_angles_avg.append((r_knee + l_knee) / 2.0)
        elif not math.isnan(r_knee):
            knee_angles_avg.append(r_knee)
        elif not math.isnan(l_knee):
            knee_angles_avg.append(l_knee)
        else:
            knee_angles_avg.append(float('nan'))

    # Phase 분류
    simple_phases = [classify_phase(a) for a in knee_angles_avg]
    rep_ids, phases = count_reps_with_context(simple_phases, knee_angles_avg)

    # 기준 자세
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "READY":
            ref_idx = i
            break
    ref_frame = sequence[ref_idx]

    # 프레임별 features
    all_feats = []
    for i in range(N):
        feats = compute_features(sequence[i], ref_frame)
        feats["knee_angle_avg"] = float(knee_angles_avg[i]) if not math.isnan(knee_angles_avg[i]) else None
        # Ensure all values are native Python float
        for k, v in feats.items():
            if hasattr(v, 'item'):  # numpy scalar
                feats[k] = v.item()
        all_feats.append(feats)

    return all_feats, phases, rep_ids, knee_angles_avg


def group_by_rep(all_feats, phases, rep_ids, knee_angles):
    """rep_id별로 프레임을 그룹핑"""
    reps = {}
    for i in range(len(all_feats)):
        rid = rep_ids[i]
        if rid == 0:
            continue
        if rid not in reps:
            reps[rid] = {"feats": [], "phases": [], "angles": []}
        reps[rid]["feats"].append(all_feats[i])
        reps[rid]["phases"].append(phases[i])
        reps[rid]["angles"].append(knee_angles[i])
    return reps


def main():
    if len(sys.argv) < 2:
        print("Usage: python score_runner_squat.py <subject_squats_path> [--weight 70]")
        sys.exit(1)

    subject_path = sys.argv[1]

    body_weight = 70.0
    if "--weight" in sys.argv:
        idx = sys.argv.index("--weight")
        body_weight = float(sys.argv[idx + 1])

    # 프로파일 로드
    profile_path = os.path.join(PARENT_DIR, "scores", "profiles", "squat.json")
    if not os.path.exists(profile_path):
        print(f"[ERROR] Profile not found: {profile_path}")
        sys.exit(1)
    profile = load_profile(profile_path)

    # Feature 추출
    print(f"[INFO] Loading from {subject_path}")
    all_feats, phases, rep_ids, knee_angles = extract_features_from_npy(subject_path)
    print(f"[INFO] {len(all_feats)} frames loaded")

    # Rep별 그룹핑
    rep_groups = group_by_rep(all_feats, phases, rep_ids, knee_angles)

    if not rep_groups:
        print("[WARN] Rep이 감지되지 않았습니다.")
        sys.exit(0)

    # Rep별 점수 계산
    rep_results = []
    for rid in sorted(rep_groups.keys()):
        rg = rep_groups[rid]
        valid_angles = [a for a in rg["angles"] if not math.isnan(a)]
        mn = min(valid_angles) if valid_angles else None
        mx = max(valid_angles) if valid_angles else None

        result = score_rep(rg["feats"], rg["phases"], profile, min_angle=mn, max_angle=mx)
        result["rep_id"] = rid
        rep_results.append(result)

    # 세트 종합
    set_result = score_set(rep_results)

    # 칼로리 계산
    calorie_result = calc_calories(profile, set_result["rep_count"], body_weight)

    # 출력
    print("=" * 55)
    print(f"  {profile['display_name']} 점수 리포트")
    print("=" * 55)
    print()

    for i, r in enumerate(rep_results):
        cumul_kcal = calorie_result["kcal_per_rep"] * (i + 1)
        print(f"[Rep {r['rep_id']}] {r['score']}점  (누적 {cumul_kcal:.2f} kcal)")
        if r["feedback"]:
            for fb in r["feedback"]:
                print(f"  {fb}")
        else:
            print("  완벽한 자세!")
        print()

    print("-" * 55)
    for line in set_result["set_feedback"]:
        print(line)
    print(f"소모 칼로리: {calorie_result['total_kcal']:.2f} kcal "
          f"(체중 {body_weight}kg, MET {calorie_result['met']}, "
          f"약 {calorie_result['duration_sec']:.0f}초)")
    print()

    # JSON 결과 저장
    scores_dir = os.path.join(PARENT_DIR, "scores", "results")
    os.makedirs(scores_dir, exist_ok=True)
    subj_name = os.path.basename(os.path.dirname(subject_path))
    out_path = os.path.join(scores_dir, f"{subj_name}_squat_score.json")

    output = {
        "exercise": "squat",
        "body_weight_kg": body_weight,
        "set_result": set_result,
        "calorie": calorie_result,
        "rep_results": rep_results,
    }

    import numpy as np

    class NumpyEncoder(json.JSONEncoder):
        def default(self, obj):
            if isinstance(obj, (np.float32, np.float64)):
                return float(obj)
            if isinstance(obj, (np.int32, np.int64)):
                return int(obj)
            return super().default(obj)

    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2, cls=NumpyEncoder)
    print(f"[OK] 결과 저장: {out_path}")


if __name__ == "__main__":
    main()
