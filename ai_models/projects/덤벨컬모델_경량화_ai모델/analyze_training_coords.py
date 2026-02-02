"""
학습 데이터 좌표 분석 스크립트

실시간 추론과 학습 데이터의 좌표 범위를 비교하기 위한 분석 도구.
원본 데이터와 LR Flip 데이터의 좌표 분포를 확인합니다.

실행: python analyze_training_coords.py
"""
import numpy as np
from pathlib import Path
import csv

# 데이터 경로 설정
DATA_DIR = Path(__file__).parent.parent / "덤벨컬_이두박근_데이터셋" / "raw"
OUTPUT_DIR = Path(__file__).parent

# 관절 인덱스 (joints_2d.npy 기준)
L_SHOULDER, R_SHOULDER = 0, 1
L_ELBOW, R_ELBOW = 2, 3
L_WRIST, R_WRIST = 4, 5


def compute_angle(p1, p2, p3):
    """2D 좌표에서 각도의 cosine 계산"""
    v1, v2 = p1[:2] - p2[:2], p3[:2] - p2[:2]  # x, y만 사용
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-8 or n2 < 1e-8:
        return 1.0
    return np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0)


def flip_joints_lr(joints):
    """좌우 반전 - 스왑 먼저, x 반전 나중 (extract_bicep_motion.py와 동일)"""
    flipped = joints.copy()
    # Step 1: 좌/우 관절 스왑
    for l, r in [(L_SHOULDER, R_SHOULDER), (L_ELBOW, R_ELBOW), (L_WRIST, R_WRIST)]:
        if l < len(flipped) and r < len(flipped):
            flipped[l], flipped[r] = flipped[r].copy(), flipped[l].copy()
    # Step 2: x좌표 미러링 (0-1 정규화 기준)
    flipped[:, 0] = 1.0 - flipped[:, 0]
    return flipped


def analyze_session(joints_data, session_name):
    """세션 좌표 분석 (joints_2d.npy: shape=(frames, 22, 3) - x, y, visibility)"""
    stats = {
        'session': session_name,
        'num_frames': len(joints_data),
        'original': {},
        'flipped': {}
    }

    # 원본 데이터 분석 (x좌표: [:, joint_idx, 0])
    ls_x = joints_data[:, L_SHOULDER, 0]
    rs_x = joints_data[:, R_SHOULDER, 0]
    lw_x = joints_data[:, L_WRIST, 0]
    rw_x = joints_data[:, R_WRIST, 0]

    # 가슴 중앙점 계산
    chest_x = (joints_data[:, L_SHOULDER, 0] + joints_data[:, R_SHOULDER, 0]) / 2
    lw_rel_x = joints_data[:, L_WRIST, 0] - chest_x
    rw_rel_x = joints_data[:, R_WRIST, 0] - chest_x

    # 컬 비율 계산
    l_curls = np.array([(1.0 - compute_angle(j[L_SHOULDER], j[L_ELBOW], j[L_WRIST])) / 2.0 for j in joints_data])
    r_curls = np.array([(1.0 - compute_angle(j[R_SHOULDER], j[R_ELBOW], j[R_WRIST])) / 2.0 for j in joints_data])

    stats['original'] = {
        'ls_x': (float(ls_x.min()), float(ls_x.max()), float(ls_x.mean())),
        'rs_x': (float(rs_x.min()), float(rs_x.max()), float(rs_x.mean())),
        'lw_x': (float(lw_x.min()), float(lw_x.max()), float(lw_x.mean())),
        'rw_x': (float(rw_x.min()), float(rw_x.max()), float(rw_x.mean())),
        'chest_x': (float(chest_x.min()), float(chest_x.max()), float(chest_x.mean())),
        'lw_rel_x': (float(lw_rel_x.min()), float(lw_rel_x.max()), float(lw_rel_x.mean())),
        'rw_rel_x': (float(rw_rel_x.min()), float(rw_rel_x.max()), float(rw_rel_x.mean())),
        'l_curl': (float(l_curls.min()), float(l_curls.max()), float(l_curls.mean())),
        'r_curl': (float(r_curls.min()), float(r_curls.max()), float(r_curls.mean())),
    }

    # LR Flip 데이터 분석
    flipped_data = np.array([flip_joints_lr(j) for j in joints_data])

    ls_x_f = flipped_data[:, L_SHOULDER, 0]
    rs_x_f = flipped_data[:, R_SHOULDER, 0]
    lw_x_f = flipped_data[:, L_WRIST, 0]
    rw_x_f = flipped_data[:, R_WRIST, 0]

    chest_x_f = (flipped_data[:, L_SHOULDER, 0] + flipped_data[:, R_SHOULDER, 0]) / 2
    lw_rel_x_f = flipped_data[:, L_WRIST, 0] - chest_x_f
    rw_rel_x_f = flipped_data[:, R_WRIST, 0] - chest_x_f

    l_curls_f = np.array([(1.0 - compute_angle(j[L_SHOULDER], j[L_ELBOW], j[L_WRIST])) / 2.0 for j in flipped_data])
    r_curls_f = np.array([(1.0 - compute_angle(j[R_SHOULDER], j[R_ELBOW], j[R_WRIST])) / 2.0 for j in flipped_data])

    stats['flipped'] = {
        'ls_x': (float(ls_x_f.min()), float(ls_x_f.max()), float(ls_x_f.mean())),
        'rs_x': (float(rs_x_f.min()), float(rs_x_f.max()), float(rs_x_f.mean())),
        'lw_x': (float(lw_x_f.min()), float(lw_x_f.max()), float(lw_x_f.mean())),
        'rw_x': (float(rw_x_f.min()), float(rw_x_f.max()), float(rw_x_f.mean())),
        'chest_x': (float(chest_x_f.min()), float(chest_x_f.max()), float(chest_x_f.mean())),
        'lw_rel_x': (float(lw_rel_x_f.min()), float(lw_rel_x_f.max()), float(lw_rel_x_f.mean())),
        'rw_rel_x': (float(rw_rel_x_f.min()), float(rw_rel_x_f.max()), float(rw_rel_x_f.mean())),
        'l_curl': (float(l_curls_f.min()), float(l_curls_f.max()), float(l_curls_f.mean())),
        'r_curl': (float(r_curls_f.min()), float(r_curls_f.max()), float(r_curls_f.mean())),
    }

    return stats


def main():
    print("=" * 60)
    print("학습 데이터 좌표 분석")
    print("=" * 60)

    # 디버그: 실제 경로 출력
    print(f"\n[DEBUG] DATA_DIR 경로: {DATA_DIR}")
    print(f"[DEBUG] DATA_DIR 존재: {DATA_DIR.exists()}")

    if not DATA_DIR.exists():
        print(f"[ERROR] 데이터 디렉토리가 존재하지 않습니다!")
        return

    # 디렉토리 구조 확인 (S##/session_###_2kg/joints_2d.npy)
    subject_dirs = sorted([d for d in DATA_DIR.iterdir() if d.is_dir() and d.name.startswith('S')])
    print(f"[DEBUG] 발견된 피험자 폴더: {[d.name for d in subject_dirs]}")

    all_stats = []

    for subject_dir in subject_dirs:
        # 각 피험자 내의 세션 폴더들 탐색
        session_dirs = sorted([d for d in subject_dir.iterdir() if d.is_dir() and d.name.startswith('session')])

        for session_dir in session_dirs:
            npy_path = session_dir / "joints_2d.npy"

            if not npy_path.exists():
                print(f"[WARN] joints_2d.npy 없음: {session_dir.name}")
                continue

            # NPY 파일 로드
            joints_data = np.load(npy_path)
            session_name = f"{subject_dir.name}/{session_dir.name}"

            print(f"[DEBUG] 로드됨: {session_name}, shape={joints_data.shape}")

            stats = analyze_session(joints_data, session_name)
            all_stats.append(stats)

        print(f"\n[{session_dir.name}] ({len(joints_data)} frames)")
        print("  === 원본 (오른팔 컬링) ===")
        print(f"    L_Shoulder x: [{stats['original']['ls_x'][0]:.3f}, {stats['original']['ls_x'][1]:.3f}] (avg: {stats['original']['ls_x'][2]:.3f})")
        print(f"    R_Shoulder x: [{stats['original']['rs_x'][0]:.3f}, {stats['original']['rs_x'][1]:.3f}] (avg: {stats['original']['rs_x'][2]:.3f})")
        print(f"    L_Wrist x:    [{stats['original']['lw_x'][0]:.3f}, {stats['original']['lw_x'][1]:.3f}] (avg: {stats['original']['lw_x'][2]:.3f})")
        print(f"    R_Wrist x:    [{stats['original']['rw_x'][0]:.3f}, {stats['original']['rw_x'][1]:.3f}] (avg: {stats['original']['rw_x'][2]:.3f})")
        print(f"    L_Curl:       [{stats['original']['l_curl'][0]:.3f}, {stats['original']['l_curl'][1]:.3f}] (avg: {stats['original']['l_curl'][2]:.3f})")
        print(f"    R_Curl:       [{stats['original']['r_curl'][0]:.3f}, {stats['original']['r_curl'][1]:.3f}] (avg: {stats['original']['r_curl'][2]:.3f})")

        print("  === LR Flip (왼팔 컬링) ===")
        print(f"    L_Shoulder x: [{stats['flipped']['ls_x'][0]:.3f}, {stats['flipped']['ls_x'][1]:.3f}] (avg: {stats['flipped']['ls_x'][2]:.3f})")
        print(f"    R_Shoulder x: [{stats['flipped']['rs_x'][0]:.3f}, {stats['flipped']['rs_x'][1]:.3f}] (avg: {stats['flipped']['rs_x'][2]:.3f})")
        print(f"    L_Wrist x:    [{stats['flipped']['lw_x'][0]:.3f}, {stats['flipped']['lw_x'][1]:.3f}] (avg: {stats['flipped']['lw_x'][2]:.3f})")
        print(f"    R_Wrist x:    [{stats['flipped']['rw_x'][0]:.3f}, {stats['flipped']['rw_x'][1]:.3f}] (avg: {stats['flipped']['rw_x'][2]:.3f})")
        print(f"    L_Curl:       [{stats['flipped']['l_curl'][0]:.3f}, {stats['flipped']['l_curl'][1]:.3f}] (avg: {stats['flipped']['l_curl'][2]:.3f})")
        print(f"    R_Curl:       [{stats['flipped']['r_curl'][0]:.3f}, {stats['flipped']['r_curl'][1]:.3f}] (avg: {stats['flipped']['r_curl'][2]:.3f})")

    # 전체 통계
    print("\n" + "=" * 60)
    print("전체 데이터 통계 요약")
    print("=" * 60)

    if all_stats:
        # 원본 데이터
        all_orig_ls_x_min = min(s['original']['ls_x'][0] for s in all_stats)
        all_orig_ls_x_max = max(s['original']['ls_x'][1] for s in all_stats)
        all_orig_rs_x_min = min(s['original']['rs_x'][0] for s in all_stats)
        all_orig_rs_x_max = max(s['original']['rs_x'][1] for s in all_stats)
        all_orig_l_curl_max = max(s['original']['l_curl'][1] for s in all_stats)
        all_orig_r_curl_max = max(s['original']['r_curl'][1] for s in all_stats)

        print("\n[원본 데이터 (오른팔 컬링)]")
        print(f"  L_Shoulder x 범위: [{all_orig_ls_x_min:.3f}, {all_orig_ls_x_max:.3f}]")
        print(f"  R_Shoulder x 범위: [{all_orig_rs_x_min:.3f}, {all_orig_rs_x_max:.3f}]")
        print(f"  L_Curl 최대: {all_orig_l_curl_max:.3f} (휴식 팔)")
        print(f"  R_Curl 최대: {all_orig_r_curl_max:.3f} (컬링 팔)")

        # Flip 데이터
        all_flip_ls_x_min = min(s['flipped']['ls_x'][0] for s in all_stats)
        all_flip_ls_x_max = max(s['flipped']['ls_x'][1] for s in all_stats)
        all_flip_rs_x_min = min(s['flipped']['rs_x'][0] for s in all_stats)
        all_flip_rs_x_max = max(s['flipped']['rs_x'][1] for s in all_stats)
        all_flip_l_curl_max = max(s['flipped']['l_curl'][1] for s in all_stats)
        all_flip_r_curl_max = max(s['flipped']['r_curl'][1] for s in all_stats)

        print("\n[LR Flip 데이터 (왼팔 컬링)]")
        print(f"  L_Shoulder x 범위: [{all_flip_ls_x_min:.3f}, {all_flip_ls_x_max:.3f}]")
        print(f"  R_Shoulder x 범위: [{all_flip_rs_x_min:.3f}, {all_flip_rs_x_max:.3f}]")
        print(f"  L_Curl 최대: {all_flip_l_curl_max:.3f} (컬링 팔)")
        print(f"  R_Curl 최대: {all_flip_r_curl_max:.3f} (휴식 팔)")

        print("\n" + "=" * 60)
        print("실시간 추론과 비교 지침")
        print("=" * 60)
        print("""
실시간 추론에서 'd' 키를 눌러 디버그 모드를 켜고 다음을 확인하세요:

1. L_Shoulder x 값이 위 범위 내에 있는지
2. R_Shoulder x 값이 위 범위 내에 있는지
3. 왼팔을 올릴 때 L_Curl이 증가하고, R_Curl은 낮게 유지되는지
4. 오른팔을 올릴 때 R_Curl이 증가하고, L_Curl은 낮게 유지되는지

값이 크게 다르다면 좌표계 변환이 필요합니다.
""")

    print("\n완료!")


if __name__ == "__main__":
    main()
