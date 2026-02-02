"""
전체 Squat 데이터에서 프레임별 특성을 추출하여 CSV로 저장.
-> all_frames_squat.csv (Isolation Forest 학습 데이터로 사용)
"""

import os
import sys
import csv
import math
import numpy as np

# label_squat_3d 모듈 임포트
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from label_squat_3d import (
    J, angle_3d, get_knee_angles, get_avg_knee_angle,
    classify_phase, classify_phase_with_context,
    compute_features, READY_THRESH,
)


def extract_all_frames(dataset_root: str, output_csv: str):
    """
    MIADatasetOfficial/train 또는 val 아래의 모든 Subject/Squats 데이터를 처리.

    Args:
        dataset_root: e.g. "MIADatasetOfficial/train"
        output_csv: 출력 CSV 경로
    """
    rows = []
    subjects = sorted([d for d in os.listdir(dataset_root)
                       if os.path.isdir(os.path.join(dataset_root, d))])

    for subj in subjects:
        sq_path = os.path.join(dataset_root, subj, "Squat")
        if not os.path.exists(sq_path):
            print(f"[SKIP] {subj}: no Squats folder")
            continue

        frame_dirs = sorted(
            [d for d in os.listdir(sq_path) if d.isdigit()],
            key=int
        )
        if not frame_dirs:
            continue

        # 전체 시퀀스 로드 (center frame)
        sequence = []
        valid_dirs = []
        for fdir in frame_dirs:
            j3d_path = os.path.join(sq_path, fdir, "joints3d.npy")
            if not os.path.exists(j3d_path):
                continue
            j3d = np.load(j3d_path)  # (30, 49, 3)
            center = j3d[j3d.shape[0] // 2]  # (49, 3)
            sequence.append(center)
            valid_dirs.append(fdir)

        if not sequence:
            continue

        sequence = np.array(sequence)  # (N, 49, 3)
        N = sequence.shape[0]

        # 기준 자세: 양쪽 무릎 각도가 READY_THRESH 이상인 첫 프레임
        ref_idx = 0
        for i in range(N):
            rk, lk = get_knee_angles(sequence[i])
            if not math.isnan(rk) and not math.isnan(lk):
                if min(rk, lk) >= READY_THRESH:
                    ref_idx = i
                    break
        ref_frame = sequence[ref_idx]

        # 무릎 각도 먼저 계산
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

        # Phase 분류 (context 활용)
        phases = []
        prev_phase = "UNKNOWN"
        prev_angle = None
        for i in range(N):
            ph = classify_phase_with_context(knee_angles_avg[i], prev_phase, prev_angle)
            phases.append(ph)
            prev_phase = ph
            prev_angle = knee_angles_avg[i]

        # 프레임별 특성 추출
        for i in range(N):
            frame = sequence[i]
            r_knee, l_knee = get_knee_angles(frame)
            feats = compute_features(frame, ref_frame)

            def fmt(v):
                if v is None:
                    return ""
                if isinstance(v, float) and math.isnan(v):
                    return ""
                return round(v, 6)

            rows.append({
                "subject": subj,
                "frame_id": valid_dirs[i],
                "phase": phases[i],
                "knee_angle_right": fmt(r_knee),
                "knee_angle_left": fmt(l_knee),
                "knee_angle_avg": fmt(knee_angles_avg[i]),
                "forward_lean": fmt(feats["forward_lean"]),
                "knee_valgus": fmt(feats["knee_valgus"]),
                "knee_over_toe_right": fmt(feats["knee_over_toe_right"]),
                "knee_over_toe_left": fmt(feats["knee_over_toe_left"]),
                "heel_lift_right": fmt(feats["heel_lift_right"]),
                "heel_lift_left": fmt(feats["heel_lift_left"]),
                "asymmetry": fmt(feats["asymmetry"]),
            })

        print(f"[OK] {subj}: {N} frames extracted")

    # CSV 저장
    if not rows:
        print("[ERROR] No rows extracted!")
        return

    fields = list(rows[0].keys())
    with open(output_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)

    print(f"\n[DONE] Total {len(rows)} rows -> {output_csv}")

    # 통계 요약
    phases_list = [r["phase"] for r in rows]
    for ph in ["READY", "DOWN", "BOTTOM", "UP", "FINISH", "MID", "UNKNOWN"]:
        cnt = phases_list.count(ph)
        if cnt > 0:
            print(f"  {ph}: {cnt} ({100*cnt/len(rows):.1f}%)")


if __name__ == "__main__":
    script_dir = os.path.dirname(os.path.abspath(__file__))
    dataset_root = os.path.join(
        os.path.dirname(script_dir),
        "MIADatasetOfficial", "train"
    )

    if len(sys.argv) >= 2:
        dataset_root = sys.argv[1]

    out_dir = os.path.join(script_dir, "file_csv")
    os.makedirs(out_dir, exist_ok=True)
    output_csv = os.path.join(out_dir, "all_frames_squat.csv")

    extract_all_frames(dataset_root, output_csv)
