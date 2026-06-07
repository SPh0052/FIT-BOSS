import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import torch
import torch.nn as nn
import numpy as np
import matplotlib.pyplot as plt
import sys

# 한글 폰트 설정
plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "personal_data")
if not os.path.exists(DATA_DIR):
    DATA_DIR = os.path.join(SCRIPT_DIR, "../../temp_run/personal_data")
SEQ_LEN = 30
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

# Custom 인덱스
L_SHOULDER, R_SHOULDER = 0, 1
L_ELBOW, R_ELBOW = 2, 3
L_WRIST, R_WRIST = 4, 5
L_HIP, R_HIP = 12, 13

# 모델 정의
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

sys.path.append(os.path.join(SCRIPT_DIR, "../../temp_run"))
try:
    from extract_bicep_motion import process_features, reorder_mediapipe_to_custom
except ImportError:
    sys.path.append(r"c:\Users\SSAFY\Desktop\S14P11E102\ai_models\temp_run")
    from extract_bicep_motion import process_features, reorder_mediapipe_to_custom

def robust_normalize(emg):
    non_zero = emg[emg > 0.01]
    if len(non_zero) == 0:
        return np.zeros_like(emg)
    max_val = np.percentile(non_zero, 95)
    if max_val < 10:
        max_val = np.percentile(emg, 99)
    if max_val < 1e-8:
        return np.zeros_like(emg)
    return np.clip(emg / max_val, 0, 1)

def main():
    print("="*80)
    print("  모델 예측 디버깅 및 문제 진단")
    print("="*80)

    # 1. 모델 로드
    gen_path = os.path.join(SCRIPT_DIR, "best_bicep_motion.pth")
    if not os.path.exists(gen_path):
        gen_path = os.path.join(SCRIPT_DIR, "../../temp_run/best_bicep_motion.pth")
    if not os.path.exists(gen_path):
        gen_path = os.path.join(SCRIPT_DIR, "final_bicep_motion.pth")

    print(f"\n[1] 모델 로드: {os.path.basename(gen_path)}")
    ckpt_gen = torch.load(gen_path, map_location=DEVICE)

    print(f"  - 체크포인트 키: {list(ckpt_gen.keys())}")
    print(f"  - input_dim: {ckpt_gen.get('input_dim', 'N/A')}")
    print(f"  - hidden_dim: {ckpt_gen.get('hidden_dim', 'N/A')}")
    print(f"  - num_heads: {ckpt_gen.get('num_heads', 'N/A')}")
    print(f"  - num_layers: {ckpt_gen.get('num_layers', 'N/A')}")

    model_gen = BicepEMGModel(
        ckpt_gen.get('input_dim', 63), 2, ckpt_gen.get('hidden_dim', 64),
        ckpt_gen.get('num_heads', 4), ckpt_gen.get('num_layers', 2), seq_len=SEQ_LEN
    ).to(DEVICE)
    model_gen.load_state_dict(ckpt_gen['model_state_dict'], strict=False)
    model_gen.eval()

    # 2. 데이터 로드
    joints_path = os.path.join(DATA_DIR, "user_video.npy")
    emg_path = os.path.join(DATA_DIR, "user_emg.npy")

    if not os.path.exists(joints_path) or not os.path.exists(emg_path):
        print("[오류] 데이터 파일이 없습니다!")
        return

    joints = np.load(joints_path)
    emg = np.load(emg_path)
    print(f"\n[2] 데이터 로드: {len(joints)} frames")
    print(f"  - Joints shape: {joints.shape}")
    print(f"  - EMG shape: {emg.shape}")
    print(f"  - EMG 원본 통계: min={emg.min():.2f}, max={emg.max():.2f}, mean={emg.mean():.2f}")

    joints = np.nan_to_num(joints)
    mp_joints = reorder_mediapipe_to_custom(joints)

    # 정규화 전 EMG 확인
    print(f"\n[3] EMG 정규화 전:")
    print(f"  - 0이 아닌 값들: {(emg > 0.01).sum()} / {len(emg)}")
    print(f"  - 95 percentile: {np.percentile(emg[emg > 0.01], 95) if (emg > 0.01).any() else 0:.2f}")

    emg_norm = robust_normalize(emg)
    print(f"\n[4] EMG 정규화 후:")
    print(f"  - min={emg_norm.min():.4f}, max={emg_norm.max():.4f}, mean={emg_norm.mean():.4f}")
    print(f"  - 0이 아닌 값들: {(emg_norm > 0.01).sum()} / {len(emg_norm)}")

    # 특징 추출
    ref_pos = np.array([mp_joints[:10, 0].mean(0), mp_joints[:10, 1].mean(0)])
    features = process_features(mp_joints, emg_norm, ref_pos)
    features = np.nan_to_num(features)

    print(f"\n[5] Feature 추출 완료:")
    print(f"  - Feature shape: {features.shape}")
    print(f"  - Feature 통계: min={features.min():.4f}, max={features.max():.4f}, mean={features.mean():.4f}")
    print(f"  - Feature std: {features.std():.4f}")

    # 시퀀스 생성
    X_seq = []
    for i in range(len(features) - SEQ_LEN + 1):
        X_seq.append(features[i:i+SEQ_LEN])
    X_seq = np.array(X_seq)
    y_true = emg_norm[SEQ_LEN-1:]

    print(f"\n[6] 시퀀스 생성:")
    print(f"  - X_seq shape: {X_seq.shape}")
    print(f"  - y_true shape: {y_true.shape}")

    # 3. 추론 - RAW LOGITS 확인
    print(f"\n[7] 모델 추론 (디버깅):")
    dataset = torch.FloatTensor(X_seq).to(DEVICE)

    with torch.no_grad():
        # 첫 배치만 테스트
        batch = dataset[:32]

        # Raw logits (sigmoid 적용 전)
        raw_logits = model_gen(batch)
        print(f"  - Raw Logits 통계:")
        print(f"    min={raw_logits.min().item():.4f}, max={raw_logits.max().item():.4f}, mean={raw_logits.mean().item():.4f}")

        # Sigmoid 적용 후
        sigmoid_output = torch.sigmoid(raw_logits)
        print(f"  - Sigmoid 적용 후:")
        print(f"    min={sigmoid_output.min().item():.4f}, max={sigmoid_output.max().item():.4f}, mean={sigmoid_output.mean().item():.4f}")

        # Right arm만 추출
        right_arm_output = sigmoid_output[:, -1, 1]
        print(f"  - Right Arm 출력:")
        print(f"    min={right_arm_output.min().item():.4f}, max={right_arm_output.max().item():.4f}, mean={right_arm_output.mean().item():.4f}")

    # 4. 전체 추론
    preds_raw = []
    preds_sigmoid = []

    batch_size = 32
    with torch.no_grad():
        for i in range(0, len(dataset), batch_size):
            batch = dataset[i:i+batch_size]

            # Raw logits
            raw = model_gen(batch)
            preds_raw.append(raw.cpu().numpy()[:, -1, 1])

            # Sigmoid 적용
            sig = torch.sigmoid(raw)
            preds_sigmoid.append(sig.cpu().numpy()[:, -1, 1])

    y_pred_raw = np.concatenate(preds_raw)
    y_pred_sigmoid = np.concatenate(preds_sigmoid)

    print(f"\n[8] 전체 예측값 통계:")
    print(f"  - Raw Logits: min={y_pred_raw.min():.4f}, max={y_pred_raw.max():.4f}, mean={y_pred_raw.mean():.4f}")
    print(f"  - Sigmoid 적용: min={y_pred_sigmoid.min():.4f}, max={y_pred_sigmoid.max():.4f}, mean={y_pred_sigmoid.mean():.4f}")
    print(f"  - Ground Truth: min={y_true.min():.4f}, max={y_true.max():.4f}, mean={y_true.mean():.4f}")

    # 5. 문제 진단
    print(f"\n" + "="*80)
    print("  문제 진단 결과")
    print("="*80)

    issues = []

    if y_pred_sigmoid.mean() < 0.01:
        issues.append("❌ Sigmoid 출력값이 너무 작음 (거의 0) -> Raw Logits가 매우 큰 음수일 가능성")

    if abs(y_pred_raw.mean()) > 10:
        issues.append("❌ Raw Logits 값이 너무 큼 -> Feature 스케일 문제 또는 모델 학습 불량")

    if features.std() < 0.01:
        issues.append("❌ Feature 분산이 너무 작음 -> 특징 추출이 제대로 안 됨")

    if emg_norm.mean() < 0.01:
        issues.append("❌ EMG 정규화 후 값이 너무 작음 -> 정규화 방법 재검토 필요")

    if len(issues) > 0:
        print("\n발견된 문제:")
        for issue in issues:
            print(f"  {issue}")
    else:
        print("\n✅ 명확한 문제를 발견하지 못했습니다.")

    # 6. 해결 방안 제시
    print(f"\n" + "="*80)
    print("  해결 방안")
    print("="*80)

    # 방안 1: Raw logits을 직접 사용 (Sigmoid 제거)
    print("\n[방안 1] Sigmoid를 제거하고 Raw Logits 직접 사용")
    y_pred_raw_scaled = y_pred_raw.copy()
    # 음수 제거
    y_pred_raw_scaled = np.maximum(y_pred_raw_scaled, 0)
    # 스케일링
    if y_pred_raw_scaled.max() > 0:
        y_pred_raw_scaled = y_pred_raw_scaled / y_pred_raw_scaled.max()

    print(f"  - 결과: min={y_pred_raw_scaled.min():.4f}, max={y_pred_raw_scaled.max():.4f}, mean={y_pred_raw_scaled.mean():.4f}")

    # 방안 2: 온도 스케일링 (Temperature Scaling)
    print("\n[방안 2] Temperature Scaling 적용")
    temperatures = [0.1, 0.5, 1.0, 2.0, 5.0]
    best_temp = 1.0
    best_mean_diff = float('inf')

    for temp in temperatures:
        y_temp = torch.sigmoid(torch.FloatTensor(y_pred_raw) / temp).numpy()
        mean_diff = abs(y_temp.mean() - y_true.mean())
        print(f"  - Temp={temp}: mean={y_temp.mean():.4f}, diff from GT={mean_diff:.4f}")
        if mean_diff < best_mean_diff:
            best_mean_diff = mean_diff
            best_temp = temp

    print(f"  - 최적 Temperature: {best_temp}")
    y_pred_temp = torch.sigmoid(torch.FloatTensor(y_pred_raw) / best_temp).numpy()

    # 방안 3: Logits에 offset 추가
    print("\n[방안 3] Logits Offset 조정")
    offsets = [-10, -5, -2, 0, 2, 5, 10]
    best_offset = 0
    best_mean_diff = float('inf')

    for offset in offsets:
        y_offset = torch.sigmoid(torch.FloatTensor(y_pred_raw) + offset).numpy()
        mean_diff = abs(y_offset.mean() - y_true.mean())
        print(f"  - Offset={offset:+d}: mean={y_offset.mean():.4f}, diff from GT={mean_diff:.4f}")
        if mean_diff < best_mean_diff:
            best_mean_diff = mean_diff
            best_offset = offset

    print(f"  - 최적 Offset: {best_offset:+d}")
    y_pred_offset = torch.sigmoid(torch.FloatTensor(y_pred_raw) + best_offset).numpy()

    # 7. 시각화
    start_frm = 0
    end_frm = min(start_frm + 300, len(y_true))
    t = range(end_frm - start_frm)

    plt.figure(figsize=(14, 12))

    plt.subplot(4, 1, 1)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_pred_sigmoid[start_frm:end_frm], label='Original (Sigmoid)', color='blue', alpha=0.7, linewidth=2)
    plt.title("Original Method (Sigmoid 적용)", fontsize=12)
    plt.ylabel("EMG")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 2)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_pred_raw_scaled[start_frm:end_frm], label='Raw Logits (Scaled)', color='red', alpha=0.7, linewidth=2)
    plt.title("방안 1: Raw Logits 직접 사용", fontsize=12)
    plt.ylabel("EMG")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 3)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_pred_temp[start_frm:end_frm], label=f'Temperature={best_temp}', color='green', alpha=0.7, linewidth=2)
    plt.title(f"방안 2: Temperature Scaling (T={best_temp})", fontsize=12)
    plt.ylabel("EMG")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 4)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_pred_offset[start_frm:end_frm], label=f'Offset={best_offset:+d}', color='orange', alpha=0.7, linewidth=2)
    plt.title(f"방안 3: Logits Offset (Offset={best_offset:+d})", fontsize=12)
    plt.xlabel("Time Frame")
    plt.ylabel("EMG")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.tight_layout()
    save_path = os.path.join(SCRIPT_DIR, "debug_solutions.png")
    plt.savefig(save_path, dpi=300, bbox_inches='tight')
    print(f"\n[저장] 해결 방안 비교 그래프: {save_path}")

    print("\n" + "="*80)
    print("  디버깅 완료!")
    print("="*80)
    print(f"\n가장 효과적인 방법:")
    print(f"  - Temperature Scaling (T={best_temp})")
    print(f"  - Logits Offset ({best_offset:+d})")
    print(f"\n이 설정을 improved_calibration.py에 적용하시겠습니까?")

    plt.show()

if __name__ == "__main__":
    main()
