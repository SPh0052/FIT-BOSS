import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE" # OpenMP 충돌 방지

import torch
import torch.nn as nn
import numpy as np
import matplotlib.pyplot as plt
from collections import deque

# 한글 폰트 설정
plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

# ========== 설정 ==========
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "personal_data") # 예상 데이터 경로
if not os.path.exists(DATA_DIR): DATA_DIR = os.path.join(SCRIPT_DIR, "../../temp_run/personal_data")
SEQ_LEN = 30
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

# MediaPipe 인덱스
MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
MP_L_ELBOW, MP_R_ELBOW = 13, 14
MP_L_WRIST, MP_R_WRIST = 15, 16
MP_L_HIP, MP_R_HIP = 23, 24

# Custom 인덱스 (extract_bicep_motion.py 기준)
L_SHOULDER, R_SHOULDER = 0, 1
L_ELBOW, R_ELBOW = 2, 3
L_WRIST, R_WRIST = 4, 5
L_HIP, R_HIP = 12, 13

# ========== 모델 정의 (BicepEMGModel) ==========
class SelfAttention(nn.Module):
    def __init__(self, hidden_dim, num_heads=4, dropout=0.1):
        super().__init__()
        self.attention = nn.MultiheadAttention(hidden_dim, num_heads, dropout=dropout, batch_first=True)
        self.norm = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x):
        attn_out, _ = self.attention(x, x, x)
        return self.norm(x + self.dropout(attn_out))

class BicepEMGModel(nn.Module):
    def __init__(self, input_dim, output_dim, hidden_dim, num_heads, num_layers, dropout=0.2, seq_len=30):
        super().__init__()
        self.input_proj = nn.Sequential(
            nn.Linear(input_dim, hidden_dim), nn.LayerNorm(hidden_dim), nn.GELU(), nn.Dropout(dropout)
        )
        self.pos_embed = nn.Parameter(torch.randn(1, seq_len, hidden_dim) * 0.02)
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=hidden_dim, nhead=num_heads, dim_feedforward=hidden_dim * 2,
            dropout=dropout, batch_first=True, activation='gelu'
        )
        self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        self.self_attention = SelfAttention(hidden_dim, num_heads, dropout)

        self.left_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2), nn.GELU(), nn.Dropout(dropout),
            nn.Linear(hidden_dim // 2, hidden_dim // 4), nn.GELU(), nn.Dropout(dropout / 2),
            nn.Linear(hidden_dim // 4, 1)
        )
        self.right_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2), nn.GELU(), nn.Dropout(dropout),
            nn.Linear(hidden_dim // 2, hidden_dim // 4), nn.GELU(), nn.Dropout(dropout / 2),
            nn.Linear(hidden_dim // 4, 1)
        )

    def forward(self, x):
        x = self.input_proj(x) + self.pos_embed
        x = self.encoder(x)
        x = self.self_attention(x)
        left_out = self.left_head(x)
        right_out = self.right_head(x)
        return torch.cat([left_out, right_out], dim=-1)

# ========== 피처 추출 로직 (extract_bicep_motion.py 발췌) ==========
def compute_angle(p1, p2, p3):
    v1, v2 = p1 - p2, p3 - p2
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-8 or n2 < 1e-8: return 1.0
    return np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0)

def compute_unit_vector(p1, p2):
    v = p2 - p1
    n = np.linalg.norm(v)
    return v / n if n > 1e-8 else np.zeros(3)

def compute_distance(p1, p2):
    return np.linalg.norm(p2 - p1)

def extract_frame_features(joints, prev_joints=None, prev_prev_joints=None, ref_shoulder_pos=None):
    ls, rs = joints[L_SHOULDER], joints[R_SHOULDER]
    le, re = joints[L_ELBOW], joints[R_ELBOW]
    lw, rw = joints[L_WRIST], joints[R_WRIST]
    try:
        lh, rh = joints[L_HIP], joints[R_HIP]
        has_hip = True
    except:
        lh = rh = np.zeros(3)
        has_hip = False

    chest_center = (ls + rs) / 2
    
    # 상대 좌표
    ls_rel, rs_rel = ls - chest_center, rs - chest_center
    le_rel, re_rel = le - chest_center, re - chest_center
    lw_rel, rw_rel = lw - chest_center, rw - chest_center

    features = []
    
    # 1. 관절 각도
    l_elbow_angle = compute_angle(ls, le, lw)
    r_elbow_angle = compute_angle(rs, re, rw)
    features.extend([l_elbow_angle, r_elbow_angle])

    sc = chest_center
    features.extend([compute_angle(sc, ls, le), compute_angle(sc, rs, re)])

    # 2. 뼈 단위벡터
    for p1, p2 in [(ls, le), (rs, re), (le, lw), (re, rw), (ls, rs)]:
        features.extend(compute_unit_vector(p1, p2).tolist())

    # 3. 보조
    sw = np.linalg.norm(rs - ls)
    features.extend([sw, lw_rel[1] - rw_rel[1], le_rel[1] - re_rel[1]])

    # 4. Bicep 특화
    l_curl = (1.0 - l_elbow_angle) / 2.0
    r_curl = (1.0 - r_elbow_angle) / 2.0
    features.extend([l_curl, r_curl])

    l_wh = ls_rel[1] - lw_rel[1]
    r_wh = rs_rel[1] - rw_rel[1]
    features.extend([l_wh, r_wh])

    vert = np.array([0, 1, 0])
    features.extend([np.dot(compute_unit_vector(le, lw), vert),
                     np.dot(compute_unit_vector(re, rw), vert)])

    features.extend((lw_rel - ls_rel).tolist())
    features.extend((rw_rel - rs_rel).tolist())

    features.append((l_curl + r_curl) / 2.0)
    features.extend([l_curl - r_curl, l_wh - r_wh])

    # 5. 거리 기반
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

    # 6. 안정성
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

def process_features_all(joints_data):
    N = len(joints_data)
    all_features = []
    angles_history = []
    
    # 참조 위치 (초기 10프레임 평균)
    ref_frames = min(10, N)
    ref_pos = np.array([joints_data[:ref_frames, L_SHOULDER].mean(0), 
                        joints_data[:ref_frames, R_SHOULDER].mean(0)])

    for i in range(N):
        prev = joints_data[i-1] if i >= 1 else None
        prev_prev = joints_data[i-2] if i >= 2 else None

        base = extract_frame_features(joints_data[i], prev, prev_prev, ref_pos)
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

def reorder_mediapipe_to_custom(mp_joints):
    # MediaPipe Index (33) -> Custom Index (14)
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

def robust_normalize(emg):
    non_zero = emg[emg > 0.01]
    if len(non_zero) == 0: return np.zeros_like(emg)
    max_val = np.percentile(non_zero, 95)
    if max_val < 10: max_val = np.percentile(emg, 99)
    if max_val < 1e-8: return np.zeros_like(emg)
    return np.clip(emg / max_val, 0, 1)

def main():
    print("="*60)
    print("  [실제 데이터 & 실제 모델] 추론 성능 비교")
    print("="*60)

    # 1. 모델 로드
    # 일반 모델
    gen_path = os.path.join(SCRIPT_DIR, "best_bicep_motion.pth")
    if not os.path.exists(gen_path): gen_path = os.path.join(SCRIPT_DIR, "../../temp_run/best_bicep_motion.pth")
    if not os.path.exists(gen_path): gen_path = os.path.join(SCRIPT_DIR, "final_bicep_motion.pth")
    
    ckpt_gen = torch.load(gen_path, map_location=DEVICE)
    model_gen = BicepEMGModel(
        ckpt_gen.get('input_dim', 63), 2, ckpt_gen.get('hidden_dim', 64),
        ckpt_gen.get('num_heads', 4), ckpt_gen.get('num_layers', 2), seq_len=SEQ_LEN
    ).to(DEVICE)
    model_gen.load_state_dict(ckpt_gen['model_state_dict'], strict=False)
    model_gen.eval()
    print(f"일반 모델 로드: {os.path.basename(gen_path)}")

    # 개인 모델
    per_path = os.path.join(SCRIPT_DIR, "my_bicep_model.pth")
    if not os.path.exists(per_path): per_path = os.path.join(SCRIPT_DIR, "../../temp_run/my_bicep_model.pth")
    if not os.path.exists(per_path):
        print("[오류] 개인 모델(my_bicep_model.pth)이 없습니다!")
        return

    ckpt_per = torch.load(per_path, map_location=DEVICE)
    model_per = BicepEMGModel(
        ckpt_per.get('input_dim', 63), 2, ckpt_per.get('hidden_dim', 64),
        ckpt_per.get('num_heads', 4), ckpt_per.get('num_layers', 2), seq_len=SEQ_LEN
    ).to(DEVICE)
    model_per.load_state_dict(ckpt_per['model_state_dict'], strict=False)
    model_per.eval()
    print(f"개인 모델 로드: {os.path.basename(per_path)}")

    # 2. 데이터 로드
    joints_path = os.path.join(DATA_DIR, "user_video.npy")
    emg_path = os.path.join(DATA_DIR, "user_emg.npy")

    if not os.path.exists(joints_path) or not os.path.exists(emg_path):
        print("[오류] 데이터 파일(user_video.npy/user_emg.npy)이 없습니다!")
        return

    joints = np.load(joints_path)
    emg = np.load(emg_path)
    print(f"데이터 로드: {len(joints)} frames")

    # 전처리
    mp_joints = reorder_mediapipe_to_custom(joints)
    emg_norm = robust_normalize(emg)
    
    # 특징 추출
    features = process_features_all(mp_joints) # (N, D)
    
    # 시퀀스 생성
    X_seq = []
    for i in range(len(features) - SEQ_LEN + 1):
        X_seq.append(features[i:i+SEQ_LEN])
    X_seq = np.array(X_seq)
    
    # 타겟 정렬 (시퀀스 마지막 기준)
    y_true = emg_norm[SEQ_LEN-1:]

    # 3. 추론
    dataset = torch.FloatTensor(X_seq).to(DEVICE)
    preds_gen = []
    preds_per = []
    
    batch_size = 32
    with torch.no_grad():
        for i in range(0, len(dataset), batch_size):
            batch = dataset[i:i+batch_size]
            
            # 일반 모델
            out_gen = torch.sigmoid(model_gen(batch))
            preds_gen.append(out_gen.cpu().numpy()[:, -1, 1]) # Right arm
            
            # 개인 모델
            out_per = torch.sigmoid(model_per(batch))
            preds_per.append(out_per.cpu().numpy()[:, -1, 1]) # Right arm

    y_gen = np.concatenate(preds_gen)
    y_per = np.concatenate(preds_per)
    
    # 4. 시각화 (구간 자르기)
    # 너무 길면 보기 힘드므로 활동이 있는 구간 300프레임 정도만
    start_frm = 100
    end_frm = min(start_frm + 300, len(y_true))
    
    plt.figure(figsize=(12, 6))
    t = range(end_frm - start_frm)
    
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='blue', linewidth=2, alpha=0.6)
    plt.plot(t, y_gen[start_frm:end_frm], label='General Model', color='red', linestyle='--', linewidth=1.5, alpha=0.8)
    plt.plot(t, y_per[start_frm:end_frm], label='Personalized Model', color='green', linewidth=2.5, alpha=0.9)

    plt.title("일반 vs 개인화 모델 실측 비교 (Real Inference)", fontsize=15, pad=20)
    plt.xlabel("시간 (프레임)", fontsize=12)
    plt.ylabel("근전도 활성도 (Normalized EMG)", fontsize=12)
    plt.legend(fontsize=11, loc='upper right')
    plt.grid(True, linestyle=':', alpha=0.6)
    
    # 저장
    save_path = os.path.join(SCRIPT_DIR, "comparison_demonstration.png")
    plt.savefig(save_path, dpi=300, bbox_inches='tight')
    print(f"[완료] 그래프 저장됨: {save_path}")

if __name__ == "__main__":
    main()
