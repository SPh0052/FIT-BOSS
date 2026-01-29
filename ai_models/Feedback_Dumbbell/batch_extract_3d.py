"""
1) only_3d_441_472 폴더의 전체 3D JSON에서 프레임별 feature를 추출
2) 하나의 통합 CSV (all_frames_3d.csv) 로 저장
"""
import json
import math
import csv
import os
import glob
import sys

# label_curl_3d.py 의 함수들 재사용
from label_curl_3d import (
    normalize_pts, angle_3d, dist3,
    classify_phase, count_reps, compute_features,
    SIDE, EXTENDED_THRESH, CURLED_THRESH,
)

PREFIX = "R" if SIDE == "Right" else "L"

FIELDS = [
    "file", "frame_idx", "phase", "rep_id",
    "elbow_angle", "elbow_drift", "shoulder_hike",
    "upper_arm_swing_angle", "wrist_angle", "spine_tilt", "torso_sway",
]


def process_one(json_path: str, ref_pts_override=None):
    """한 파일에서 프레임별 feature 행 리스트를 반환"""
    with open(json_path, "r", encoding="utf-8") as f:
        data = json.load(f)

    frames = data.get("frames", [])
    if not frames:
        return []

    pts_seq = [normalize_pts(fr.get("pts", {})) for fr in frames]

    # elbow angles
    S, E, W = PREFIX + "Shoulder", PREFIX + "Elbow", PREFIX + "Wrist"
    angles = []
    for pts in pts_seq:
        if S in pts and E in pts and W in pts:
            angles.append(angle_3d(pts[S], pts[E], pts[W]))
        else:
            angles.append(None)

    phases = [classify_phase(a) for a in angles]
    rep_ids = count_reps(phases)

    # ref = 첫 EXT 프레임
    ref_idx = 0
    for i, ph in enumerate(phases):
        if ph == "EXT":
            ref_idx = i
            break
    ref_pts = ref_pts_override if ref_pts_override else pts_seq[ref_idx]

    basename = os.path.basename(json_path)
    rows = []
    for i in range(len(frames)):
        feats = compute_features(pts_seq[i], ref_pts, side=PREFIX)
        rows.append({
            "file": basename,
            "frame_idx": i,
            "phase": phases[i],
            "rep_id": rep_ids[i],
            "elbow_angle": "" if angles[i] is None else round(angles[i], 3),
            "elbow_drift": "" if feats["elbow_drift"] is None else round(feats["elbow_drift"], 4),
            "shoulder_hike": "" if feats["shoulder_hike"] is None else round(feats["shoulder_hike"], 4),
            "upper_arm_swing_angle": "" if feats["upper_arm_swing_angle"] is None else round(feats["upper_arm_swing_angle"], 3),
            "wrist_angle": "" if feats["wrist_angle"] is None else round(feats["wrist_angle"], 3),
            "spine_tilt": "" if feats["spine_tilt"] is None else round(feats["spine_tilt"], 4),
            "torso_sway": "" if feats["torso_sway"] is None else round(feats["torso_sway"], 4),
        })
    return rows


def main():
    script_dir = os.path.dirname(os.path.abspath(__file__))
    input_dir = os.path.join(script_dir, "only_3d_441_472")
    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)

    files = sorted(glob.glob(os.path.join(input_dir, "*-3d.json")))
    print(f"[INFO] Found {len(files)} 3D JSON files")

    out_path = os.path.join(out_dir, "all_frames_3d.csv")
    total_rows = 0
    errors = 0

    with open(out_path, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=FIELDS)
        writer.writeheader()

        for idx, fp in enumerate(files):
            try:
                rows = process_one(fp)
                writer.writerows(rows)
                total_rows += len(rows)
            except Exception as e:
                errors += 1
                print(f"  [ERR] {os.path.basename(fp)}: {e}")

            if (idx + 1) % 200 == 0:
                print(f"  [{idx+1}/{len(files)}] processed, {total_rows} rows so far")

    print(f"[DONE] {out_path}")
    print(f"  Files: {len(files)}, Rows: {total_rows}, Errors: {errors}")


if __name__ == "__main__":
    main()
