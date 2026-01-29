"""
전체 SideLunge 데이터에서 프레임별 특성을 추출하여 CSV로 저장.
→ all_frames_side_lunge.csv (Isolation Forest 학습 데이터로 사용)
"""

import os
import sys
import csv
import math
import numpy as np

# label_side_lunge_3d 모듈 임포트
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from label_side_lunge_3d import (
    J, angle_3d, detect_lunge_direction, classify_phase,
    compute_features, STANDING_THRESH, BOTTOM_THRESH, com_from_joints,
)


def extract_all_frames(dataset_root: str, output_csv: str):
    """
    MIADatasetOfficial/train 또는 val 아래의 모든 Subject/SideLunges 데이터를 처리.

    Args:
        dataset_root: e.g. "MIADatasetOfficial/train"
        output_csv: 출력 CSV 경로
    """
    rows = []
    subjects = sorted([d for d in os.listdir(dataset_root)
                       if os.path.isdir(os.path.join(dataset_root, d))])

    for subj in subjects:
        sl_path = os.path.join(dataset_root, subj, "SideLunges")
        if not os.path.exists(sl_path):
            print(f"[SKIP] {subj}: no SideLunges folder")
            continue

        frame_dirs = sorted(
            [d for d in os.listdir(sl_path) if d.isdigit()],
            key=int
        )
        if not frame_dirs:
            continue

        # 전체 시퀀스 로드 (center frame)
        sequence = []
        valid_dirs = []
        for fdir in frame_dirs:
            j3d_path = os.path.join(sl_path, fdir, "joints3d.npy")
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

        # 기준 자세: 첫 프레임에서 양쪽 무릎 각도가 가장 큰 프레임
        ref_idx = 0
        for i in range(N):
            rk = angle_3d(sequence[i][J.R_HIP], sequence[i][J.R_KNEE], sequence[i][J.R_ANKLE])
            lk = angle_3d(sequence[i][J.L_HIP], sequence[i][J.L_KNEE], sequence[i][J.L_ANKLE])
            if not math.isnan(rk) and not math.isnan(lk):
                if min(rk, lk) >= STANDING_THRESH:
                    ref_idx = i
                    break
        ref_frame = sequence[ref_idx]

        # 프레임별 특성 추출
        for i in range(N):
            frame = sequence[i]
            direction = detect_lunge_direction(frame)

            # 무릎 각도
            if direction == "LEFT":
                hip_m, knee_m, ankle_m = J.L_HIP, J.L_KNEE, J.L_ANKLE
                hip_o, knee_o, ankle_o = J.R_HIP, J.R_KNEE, J.R_ANKLE
            elif direction == "RIGHT":
                hip_m, knee_m, ankle_m = J.R_HIP, J.R_KNEE, J.R_ANKLE
                hip_o, knee_o, ankle_o = J.L_HIP, J.L_KNEE, J.L_ANKLE
            else:
                hip_m, knee_m, ankle_m = J.L_HIP, J.L_KNEE, J.L_ANKLE
                hip_o, knee_o, ankle_o = J.R_HIP, J.R_KNEE, J.R_ANKLE

            ka_m = angle_3d(frame[hip_m], frame[knee_m], frame[ankle_m])
            ka_o = angle_3d(frame[hip_o], frame[knee_o], frame[ankle_o])
            phase = classify_phase(ka_m, ka_o)

            feats = compute_features(frame, ref_frame, direction)

            def fmt(v):
                if v is None:
                    return ""
                if isinstance(v, float) and math.isnan(v):
                    return ""
                return round(v, 6)

            rows.append({
                "subject": subj,
                "frame_id": valid_dirs[i],
                "direction": direction,
                "phase": phase,
                "knee_angle_moving": fmt(ka_m),
                "knee_angle_opposite": fmt(ka_o),
                "forward_lean": fmt(feats["forward_lean"]),
                "knee_over_toe": fmt(feats["knee_over_toe"]),
                "pelvis_level": fmt(feats["pelvis_level"]),
                "weight_shift": fmt(feats["weight_shift"]),
                "heel_lift": fmt(feats["heel_lift"]),
                "opposite_knee_bend": fmt(feats["opposite_knee_bend"]),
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

    print(f"\n[DONE] Total {len(rows)} rows → {output_csv}")

    # 통계 요약
    phases = [r["phase"] for r in rows]
    for ph in ["START", "BOTTOM", "MID", "UNKNOWN"]:
        cnt = phases.count(ph)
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
    output_csv = os.path.join(out_dir, "all_frames_side_lunge.csv")

    extract_all_frames(dataset_root, output_csv)
