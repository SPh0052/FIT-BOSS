"""
덤벨컬 EMG 데이터 전처리 (좌/우 이두박근 분리 출력)

OUTPUT_DIM = 2:
- output[0] = 왼쪽 이두박근 EMG
- output[1] = 오른쪽 이두박근 EMG

원본 데이터 (오른팔 덤벨컬): target = [0, emg]
LR Flip 데이터 (왼팔 덤벨컬): target = [emg, 0]

실행: python extract_bicep_motion.py
"""
import os
import json
import numpy as np
from pathlib import Path
from typing import List, Tuple
from scipy.interpolate import interp1d

# ========== 설정 ==========
DATA_DIR = Path(__file__).parent.parent / "덤벨컬_이두박근_데이터셋" / "raw"
OUTPUT_DIR = Path(__file__).parent
SEQ_LEN = 30
STRIDE = 8
VAL_RATIO = 0.2

# 관절 인덱스 (데이터셋 기준)
L_SHOULDER, R_SHOULDER = 0, 1
L_ELBOW, R_ELBOW = 2, 3
L_WRIST, R_WRIST = 4, 5
L_HIP, R_HIP = 12, 13

# 증강 설정
TIME_STRETCH_FACTORS = [0.8, 1.0, 1.2]
JITTER_STD = 0.005
PEAK_THRESHOLD = 0.4
PEAK_OVERSAMPLE = 3

# 출력 차원 (좌/우 분리)
OUTPUT_DIM = 2  # [left_bicep, right_bicep]

# ========== 비활성 팔 노이즈 설정 (0 대신 자연스러운 베이스라인) ==========
INACTIVE_BASELINE_MIN = 0.01  # 비활성 팔 최소값
INACTIVE_BASELINE_MAX = 0.05  # 비활성 팔 최대값

# 중립 상태 임계값 (EMG가 이 값 이하일 때 양팔 모두 휴식으로 간주)
NEUTRAL_THRESHOLD = 0.15

# 중립 상태 데이터 비율 (전체 데이터의 N%)
NEUTRAL_DATA_RATIO = 0.15


def compute_angle(p1, p2, p3):
    v1, v2 = p1 - p2, p3 - p2
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-8 or n2 < 1e-8:
        return 1.0
    return np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0)

def reorder_mediapipe_to_custom(mp_joints):
    """
    MediaPipe(33) -> extract_bicep_motion Custom Index 변환
    
    Custom Index (extract_bicep_motion.py):
    L_SHOULDER=0, R_SHOULDER=1
    L_ELBOW=2, R_ELBOW=3
    L_WRIST=4, R_WRIST=5
    L_HIP=12, R_HIP=13
    """
    # MediaPipe Indices
    MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
    MP_L_ELBOW, MP_R_ELBOW = 13, 14
    MP_L_WRIST, MP_R_WRIST = 15, 16
    MP_L_HIP, MP_R_HIP = 23, 24
    
    N = len(mp_joints)
    new_joints = np.zeros((N, 14, 3)) 
    
    new_joints[:, 0] = mp_joints[:, MP_L_SHOULDER]
    new_joints[:, 1] = mp_joints[:, MP_R_SHOULDER]
    new_joints[:, 2] = mp_joints[:, MP_L_ELBOW]
    new_joints[:, 3] = mp_joints[:, MP_R_ELBOW]
    new_joints[:, 4] = mp_joints[:, MP_L_WRIST]
    new_joints[:, 5] = mp_joints[:, MP_R_WRIST]
    new_joints[:, 12] = mp_joints[:, MP_L_HIP]
    new_joints[:, 13] = mp_joints[:, MP_R_HIP]
    
    return new_joints


def compute_unit_vector(p1, p2):
    v = p2 - p1
    n = np.linalg.norm(v)
    return v / n if n > 1e-8 else np.zeros(3)


def compute_distance(p1, p2):
    return np.linalg.norm(p2 - p1)


def extract_frame_features(joints, prev_joints=None, prev_prev_joints=None, ref_shoulder_pos=None):
    """
    60차원 피처 추출 (가슴 중앙 기준 상대 좌표 사용)

    좌우 독립성을 위해:
    - 절대 좌표 대신 가슴 중앙(chest center) 기준 상대 좌표 사용
    - 각 팔의 피처가 반대쪽 팔에 최소한으로 영향받도록 설계
    """
    ls, rs = joints[L_SHOULDER], joints[R_SHOULDER]
    le, re = joints[L_ELBOW], joints[R_ELBOW]
    lw, rw = joints[L_WRIST], joints[R_WRIST]

    try:
        lh, rh = joints[L_HIP], joints[R_HIP]
        has_hip = True
    except:
        lh = rh = np.zeros(3)
        has_hip = False

    # ========== 가슴 중앙점 기준 상대 좌표 계산 ==========
    chest_center = (ls + rs) / 2

    # 상대 좌표로 변환 (위치 불변성 확보)
    ls_rel = ls - chest_center
    rs_rel = rs - chest_center
    le_rel = le - chest_center
    re_rel = re - chest_center
    lw_rel = lw - chest_center
    rw_rel = rw - chest_center

    features = []

    # 1. 관절 각도 (4) - 스케일 불변
    l_elbow_angle = compute_angle(ls, le, lw)
    r_elbow_angle = compute_angle(rs, re, rw)
    features.extend([l_elbow_angle, r_elbow_angle])

    sc = chest_center  # 가슴 중앙 = 어깨 중앙
    features.extend([compute_angle(sc, ls, le), compute_angle(sc, rs, re)])

    # 2. 뼈 단위벡터 (15) - 방향만, 스케일 불변
    for p1, p2 in [(ls, le), (rs, re), (le, lw), (re, rw), (ls, rs)]:
        features.extend(compute_unit_vector(p1, p2).tolist())

    # 3. 보조 - 상대 좌표 기반 (3)
    sw = np.linalg.norm(rs - ls)  # 어깨 너비 (정규화 기준)
    features.extend([sw, lw_rel[1] - rw_rel[1], le_rel[1] - re_rel[1]])

    # 4. Bicep 특화 - 좌우 독립 피처 (15)
    l_curl = (1.0 - l_elbow_angle) / 2.0
    r_curl = (1.0 - r_elbow_angle) / 2.0
    features.extend([l_curl, r_curl])

    # 손목-어깨 높이차 (상대 좌표)
    l_wh = ls_rel[1] - lw_rel[1]
    r_wh = rs_rel[1] - rw_rel[1]
    features.extend([l_wh, r_wh])

    # 전완 수직성
    vert = np.array([0, 1, 0])
    features.extend([np.dot(compute_unit_vector(le, lw), vert),
                     np.dot(compute_unit_vector(re, rw), vert)])

    # 손목-어깨 오프셋 (상대 좌표 기반)
    features.extend((lw_rel - ls_rel).tolist())
    features.extend((rw_rel - rs_rel).tolist())

    # 좌우 비교 피처 (차이값)
    features.append((l_curl + r_curl) / 2.0)
    features.extend([l_curl - r_curl, l_wh - r_wh])

    # 5. 거리 기반 (6)
    l_dist = compute_distance(ls, lw)
    r_dist = compute_distance(rs, rw)
    l_dist_n = l_dist / sw if sw > 0.01 else l_dist
    r_dist_n = r_dist / sw if sw > 0.01 else r_dist
    features.extend([l_dist_n, r_dist_n])

    if prev_joints is not None:
        pl_dist = compute_distance(prev_joints[L_SHOULDER], prev_joints[L_WRIST])
        pr_dist = compute_distance(prev_joints[R_SHOULDER], prev_joints[R_WRIST])
        l_dv, r_dv = l_dist - pl_dist, r_dist - pr_dist
    else:
        l_dv = r_dv = 0.0
        pl_dist, pr_dist = l_dist, r_dist

    features.extend([l_dv, r_dv])

    if prev_joints is not None and prev_prev_joints is not None:
        ppl_dist = compute_distance(prev_prev_joints[L_SHOULDER], prev_prev_joints[L_WRIST])
        ppr_dist = compute_distance(prev_prev_joints[R_SHOULDER], prev_prev_joints[R_WRIST])
        features.extend([l_dv - (pl_dist - ppl_dist), r_dv - (pr_dist - ppr_dist)])
    else:
        features.extend([0.0, 0.0])

    # 6. 안정성 (4)
    if ref_shoulder_pos is not None:
        features.extend([np.linalg.norm(ls - ref_shoulder_pos[0]),
                         np.linalg.norm(rs - ref_shoulder_pos[1])])
    else:
        features.extend([0.0, 0.0])

    if has_hip:
        hc = (lh + rh) / 2
        features.extend([np.linalg.norm(sc[:2] - hc[:2]), abs(lh[2] - rh[2])])
    else:
        features.extend([0.0, 0.0])

    return np.array(features, dtype=np.float32)


def extract_angles_only(joints):
    ls, rs = joints[L_SHOULDER], joints[R_SHOULDER]
    le, re = joints[L_ELBOW], joints[R_ELBOW]
    lw, rw = joints[L_WRIST], joints[R_WRIST]
    sc = (ls + rs) / 2
    return np.array([
        compute_angle(ls, le, lw), compute_angle(rs, re, rw),
        compute_angle(sc, ls, le), compute_angle(sc, rs, re)
    ], dtype=np.float32)


def flip_joints_lr(joints):
    """
    좌우 반전 (미러링) - 올바른 순서: 스왑 먼저, x 반전 나중

    예시 (오른팔 컬링 → 왼팔 컬링 변환):
    원본: L_SHOULDER[0]=[0.3,y,z], R_SHOULDER[1]=[0.7,y,z] (오른팔 컬링)
    스왑: L_SHOULDER[0]=[0.7,y,z], R_SHOULDER[1]=[0.3,y,z]
    x반전: L_SHOULDER[0]=[0.3,y,z], R_SHOULDER[1]=[0.7,y,z] (왼팔 컬링!)

    결과: 오른팔 컬링 데이터가 왼팔 컬링 데이터로 올바르게 변환됨
    """
    flipped = joints.copy()

    # Step 1: 먼저 좌/우 관절 데이터 스왑 (어느 팔이 컬링하는지 교환)
    for l, r in [(L_SHOULDER, R_SHOULDER), (L_ELBOW, R_ELBOW), (L_WRIST, R_WRIST), (L_HIP, R_HIP)]:
        if l < len(flipped) and r < len(flipped):
            flipped[l], flipped[r] = flipped[r].copy(), flipped[l].copy()

    # Step 2: 그 다음 x좌표 미러링 (화면상 위치 반전)
    flipped[:, 0] = 1.0 - flipped[:, 0]

    return flipped


def add_jitter(joints, std=0.005):
    return joints + np.random.normal(0, std, joints.shape)


def time_stretch(joints, emg, factor):
    N = len(joints)
    new_N = int(N * factor)
    if new_N < SEQ_LEN:
        return joints, emg

    old_idx = np.arange(N)
    new_idx = np.linspace(0, N - 1, new_N)

    new_joints = np.zeros((new_N, joints.shape[1], joints.shape[2]))
    for j in range(joints.shape[1]):
        for c in range(joints.shape[2]):
            new_joints[:, j, c] = interp1d(old_idx, joints[:, j, c])(new_idx)

    new_emg = interp1d(old_idx, emg)(new_idx)
    return new_joints, new_emg


def normalize_emg(emg):
    max_val = np.percentile(emg, 99)
    if max_val < 1e-8:
        return np.zeros_like(emg)
    return np.clip(emg / max_val, 0, 1)


def has_peak(emg_seq, threshold=PEAK_THRESHOLD):
    """시퀀스에 피크가 포함되어 있는지 확인 (2채널 지원)"""
    if len(emg_seq.shape) == 1:
        return np.max(emg_seq) > threshold
    else:
        return np.max(emg_seq) > threshold


def process_features(joints_data, emg_data, ref_shoulder_pos):
    """피처 추출"""
    N = len(joints_data)
    all_features = []
    angles_history = []

    for i in range(N):
        prev = joints_data[i-1] if i >= 1 else None
        prev_prev = joints_data[i-2] if i >= 2 else None

        base = extract_frame_features(joints_data[i], prev, prev_prev, ref_shoulder_pos)
        angles = extract_angles_only(joints_data[i])
        angles_history.append(angles)

        vel = angles_history[-1] - angles_history[-2] if len(angles_history) >= 2 else np.zeros(4, dtype=np.float32)
        acc = vel - (angles_history[-2] - angles_history[-3]) if len(angles_history) >= 3 else np.zeros(4, dtype=np.float32)

        motion_mag = np.array([np.abs(vel).sum()], dtype=np.float32)
        elbow_vel = vel[:2]
        elbow_acc = acc[:2]

        extra = np.array([
            abs(vel[0]) + abs(vel[1]),
            base[40] + base[41] if len(base) > 41 else 0,
            motion_mag[0] / 4.0
        ], dtype=np.float32)

        full = np.concatenate([base, vel, acc, motion_mag, elbow_vel, elbow_acc, extra])
        all_features.append(full)

    return np.array(all_features)


def generate_baseline_noise(shape):
    """
    비활성 팔을 위한 자연스러운 베이스라인 노이즈 생성

    0으로 완전히 죽이지 않고 0.01~0.05 사이의 랜덤 노이즈를 줘서
    실제 근육처럼 낮은 수치에서 자연스럽게 살아있는 느낌을 줌
    """
    return np.random.uniform(INACTIVE_BASELINE_MIN, INACTIVE_BASELINE_MAX, shape)


def process_session(joints, emg, augment=True) -> Tuple[List, List]:
    """
    세션 처리 (좌/우 완전 분리 출력, 상호 간섭 방지)

    핵심 전략:
    1. Case A (오른팔 학습): Right_Bicep = 실제 EMG, Left_Bicep = 노이즈(0.01~0.05)
    2. Case B (왼팔 학습): Left_Bicep = 실제 EMG, Right_Bicep = 노이즈(0.01~0.05)
    3. 중립 상태: 양팔 모두 베이스라인 노이즈

    출력 형식: [Left_Bicep, Right_Bicep]
    """
    N = len(joints)
    if N < SEQ_LEN:
        return [], []

    emg_norm = normalize_emg(emg)

    X_list, y_list = [], []
    X_peak, y_peak = [], []

    variants = []

    # ========== Case A: 오른팔 컬링 (원본 데이터) ==========
    # Right_Bicep = 실제 센서값, Left_Bicep = 베이스라인 노이즈
    left_baseline = generate_baseline_noise(emg_norm.shape)  # 랜덤 노이즈
    emg_right_arm = np.stack([left_baseline, emg_norm], axis=-1)  # [L=noise, R=emg]
    variants.append(("original_right", joints, emg_right_arm, False))

    if augment:
        # ========== Case B: 왼팔 컬링 (LR Flip 데이터) ==========
        # Left_Bicep = 실제 센서값, Right_Bicep = 베이스라인 노이즈
        flipped_joints = np.array([flip_joints_lr(j) for j in joints])
        right_baseline = generate_baseline_noise(emg_norm.shape)  # 새로운 랜덤 노이즈
        emg_left_arm = np.stack([emg_norm, right_baseline], axis=-1)  # [L=emg, R=noise]
        variants.append(("flipped_left", flipped_joints, emg_left_arm, True))

        # ========== 중립 상태 증강 (양팔 모두 휴식) ==========
        # 양팔 모두 베이스라인 노이즈 (0 아님!)
        neutral_left = generate_baseline_noise(emg_norm.shape)
        neutral_right = generate_baseline_noise(emg_norm.shape)
        emg_neutral = np.stack([neutral_left, neutral_right], axis=-1)
        variants.append(("neutral_both", joints, emg_neutral, False))

        # Time stretch 변형
        for f in TIME_STRETCH_FACTORS:
            if f != 1.0:
                sj, se = time_stretch(joints, emg_norm, f)
                N_stretched = len(se)

                # 오른팔 time stretch
                left_noise = generate_baseline_noise(se.shape)
                se_right = np.stack([left_noise, se], axis=-1)
                variants.append((f"time_{f}_right", sj, se_right, False))

                # 왼팔 time stretch (LR flip)
                fj = np.array([flip_joints_lr(j) for j in sj])
                right_noise = generate_baseline_noise(se.shape)
                se_left = np.stack([se, right_noise], axis=-1)
                variants.append((f"time_{f}_left", fj, se_left, True))

    for name, jv, ev, is_left in variants:
        Nv = len(jv)
        if Nv < SEQ_LEN:
            continue

        ref_frames = min(10, Nv)
        ref_pos = np.array([jv[:ref_frames, L_SHOULDER].mean(0), jv[:ref_frames, R_SHOULDER].mean(0)])

        features = process_features(jv, ev, ref_pos)

        # 시퀀스 추출
        for start in range(0, Nv - SEQ_LEN + 1, STRIDE):
            end = start + SEQ_LEN
            X_seq = features[start:end]
            y_seq = ev[start:end]  # shape: (SEQ_LEN, 2)

            if has_peak(y_seq):
                X_peak.append(X_seq)
                y_peak.append(y_seq)
            else:
                X_list.append(X_seq)
                y_list.append(y_seq)

        # Jittering (neutral 제외 - 이미 저품질 데이터)
        if augment and name in ["original", "lr_flip"]:
            jv_jit = add_jitter(jv, JITTER_STD)
            features_jit = process_features(jv_jit, ev, ref_pos)

            for start in range(0, Nv - SEQ_LEN + 1, STRIDE):
                end = start + SEQ_LEN
                X_seq = features_jit[start:end]
                y_seq = ev[start:end]

                if has_peak(y_seq):
                    X_peak.append(X_seq)
                    y_peak.append(y_seq)
                else:
                    X_list.append(X_seq)
                    y_list.append(y_seq)

    # 피크 오버샘플링
    for _ in range(PEAK_OVERSAMPLE - 1):
        X_list.extend(X_peak)
        y_list.extend(y_peak)

    X_list.extend(X_peak)
    y_list.extend(y_peak)

    return X_list, y_list


def main():
    print("=" * 60)
    print("덤벨컬 EMG 데이터 전처리 (좌/우 분리 출력)")
    print("=" * 60)
    print(f"출력 차원: {OUTPUT_DIM} (left_bicep, right_bicep)")
    print(f"원본(오른팔): [0, emg], LR Flip(왼팔): [emg, 0]")
    print(f"피크 오버샘플링: {PEAK_OVERSAMPLE}x")
    print(f"피크 기준: EMG > {PEAK_THRESHOLD}")

    all_X, all_y = [], []
    peak_count, non_peak_count = 0, 0

    subjects = sorted([d for d in DATA_DIR.iterdir() if d.is_dir()])
    print(f"\n총 {len(subjects)}명의 피험자")

    for subj_dir in subjects:
        for sess_dir in sorted([d for d in subj_dir.iterdir() if d.is_dir()]):
            # joints_2d.npy 사용 (MediaPipe와 동일한 정규화 좌표 0-1)
            # 기존 joints_all.npy는 3D 월드 좌표(미터)로 실시간 추론과 호환되지 않음
            jp = sess_dir / "joints_2d.npy"
            ep = sess_dir / "emg_synced.npy"

            if not jp.exists() or not ep.exists():
                # joints_2d.npy가 없으면 joints_all.npy 시도 (fallback)
                jp_fallback = sess_dir / "joints_all.npy"
                if jp_fallback.exists():
                    print(f"  [WARN] Using joints_all.npy for {sess_dir.name} (coordinate mismatch risk)")
                    jp = jp_fallback
                else:
                    continue

            joints = np.load(jp)
            emg = np.load(ep)

            print(f"  {subj_dir.name}/{sess_dir.name}: {len(joints)} frames", end="")

            X_list, y_list = process_session(joints, emg, augment=True)

            if X_list:
                for y in y_list:
                    if has_peak(y):
                        peak_count += 1
                    else:
                        non_peak_count += 1

                all_X.extend(X_list)
                all_y.extend(y_list)
                print(f" → {len(X_list)} sequences")
            else:
                print(" → skipped")

    X = np.array(all_X, dtype=np.float32)
    y = np.array(all_y, dtype=np.float32)

    print(f"\n총 시퀀스: {len(X)}")
    print(f"피크 시퀀스: {peak_count} ({100*peak_count/len(X):.1f}%)")
    print(f"비피크 시퀀스: {non_peak_count} ({100*non_peak_count/len(X):.1f}%)")
    print(f"X shape: {X.shape}")
    print(f"y shape: {y.shape}")  # Should be (N, SEQ_LEN, 2)

    # 분할
    n = len(X)
    idx = np.random.permutation(n)
    val_n = int(n * VAL_RATIO)

    X_train, y_train = X[idx[val_n:]], y[idx[val_n:]]
    X_val, y_val = X[idx[:val_n]], y[idx[:val_n]]

    print(f"\n학습: {len(X_train)}, 검증: {len(X_val)}")

    # 저장
    np.save(OUTPUT_DIR / "X_train_motion.npy", X_train)
    np.save(OUTPUT_DIR / "y_train_motion.npy", y_train)
    np.save(OUTPUT_DIR / "X_val_motion.npy", X_val)
    np.save(OUTPUT_DIR / "y_val_motion.npy", y_val)

    with open(OUTPUT_DIR / "scale_params_motion.json", "w") as f:
        json.dump({
            "input_dim": int(X.shape[-1]),
            "output_dim": OUTPUT_DIM,
            "seq_len": SEQ_LEN,
            "peak_threshold": PEAK_THRESHOLD,
            "peak_oversample": PEAK_OVERSAMPLE,
            "feature_mean": X.mean(axis=(0, 1)).tolist(),
            "feature_std": X.std(axis=(0, 1)).tolist(),
        }, f, indent=2)

    print("\n저장 완료!")
    print(f"y_train shape: {y_train.shape}")
    print(f"y_val shape: {y_val.shape}")


if __name__ == "__main__":
    main()
