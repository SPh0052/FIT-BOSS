"""
Side Lunge 점수 환산 실행 스크립트.

사용법:
  python score_runner_side_lunge.py <subject_sidelunges_path> [--weight 70]

MIADatasetOfficial의 Subject SideLunges 폴더에서 feature를 추출하고,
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

from label_side_lunge_3d import (
    J, angle_3d, detect_lunge_direction, classify_phase,
    compute_features, count_reps, load_subject_sequence,
    build_rep_summaries, STANDING_THRESH, ROM_BOTTOM_BAD,
)
from engine import load_profile, score_rep, score_set, calc_calories


def extract_features_from_npy(subject_path: str):
    """Subject SideLunges 폴더에서 프레임별 feature, phase, rep_id 추출"""
    frame_dirs = sorted(
        [d for d in os.listdir(subject_path) if d.isdigit()],
        key=int
    )
    sequence = load_subject_sequence(subject_path)
    N = sequence.shape[0]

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

    # 프레임별 features
    all_feats = []
    for i in range(N):
        feats = compute_features(sequence[i], ref_frame, directions[i])
        feats["knee_angle_moving"] = float(knee_angles_m[i])
        feats["knee_angle_opposite"] = float(knee_angles_o[i])
        # Ensure all values are native Python float
        for k, v in feats.items():
            if hasattr(v, 'item'):  # numpy scalar
                feats[k] = v.item()
        all_feats.append(feats)

    return all_feats, phases, rep_ids, knee_angles_m, directions


def group_by_rep(all_feats, phases, rep_ids, knee_angles, directions):
    """rep_id별로 프레임을 그룹핑"""
    reps = {}
    for i in range(len(all_feats)):
        rid = rep_ids[i]
        if rid == 0:
            continue
        if rid not in reps:
            reps[rid] = {"feats": [], "phases": [], "angles": [], "direction": "UNKNOWN"}
        reps[rid]["feats"].append(all_feats[i])
        reps[rid]["phases"].append(phases[i])
        reps[rid]["angles"].append(knee_angles[i])
        if directions[i] not in ("NEUTRAL", "UNKNOWN"):
            reps[rid]["direction"] = directions[i]
    return reps


def main():
    if len(sys.argv) < 2:
        print("Usage: python score_runner_side_lunge.py <subject_sidelunges_path> [--weight 70]")
        sys.exit(1)

    subject_path = sys.argv[1]

    body_weight = 70.0
    if "--weight" in sys.argv:
        idx = sys.argv.index("--weight")
        body_weight = float(sys.argv[idx + 1])

    # 프로파일 로드
    profile_path = os.path.join(PARENT_DIR, "scores", "profiles", "side_lunge.json")
    if not os.path.exists(profile_path):
        print(f"[ERROR] Profile not found: {profile_path}")
        sys.exit(1)
    profile = load_profile(profile_path)

    # Feature 추출
    print(f"[INFO] Loading from {subject_path}")
    all_feats, phases, rep_ids, knee_angles, directions = extract_features_from_npy(subject_path)
    print(f"[INFO] {len(all_feats)} frames loaded")

    # Rep별 그룹핑
    rep_groups = group_by_rep(all_feats, phases, rep_ids, knee_angles, directions)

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
        result["direction"] = rg["direction"]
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
        dir_str = f"[{r['direction']}]" if r.get("direction") else ""
        print(f"[Rep {r['rep_id']}] {dir_str} {r['score']}점  (누적 {cumul_kcal:.2f} kcal)")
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
    out_path = os.path.join(scores_dir, f"{subj_name}_side_lunge_score.json")

    output = {
        "exercise": "side_lunge",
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
