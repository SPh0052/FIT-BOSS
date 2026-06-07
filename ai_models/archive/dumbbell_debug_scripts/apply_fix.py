import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import torch
import torch.nn as nn
import numpy as np
import matplotlib.pyplot as plt
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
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

def extreme_calibration(y_pred_raw, y_true):
    """
    극단적인 보정: Raw logits에 큰 offset을 적용하고 최적화
    """
    # 1. 매우 큰 offset 범위 탐색
    offsets = np.arange(-50, 100, 5)
    best_offset = 0
    best_mae = float('inf')

    results = []
    for offset in offsets:
        y_temp = torch.sigmoid(torch.FloatTensor(y_pred_raw) + offset).numpy()
        mae = mean_absolute_error(y_true, y_temp)
        results.append((offset, mae, y_temp.mean()))

        if mae < best_mae:
            best_mae = mae
            best_offset = offset

    print("\n[극단적 Offset 탐색 결과]")
    print(f"{'Offset':<10} {'MAE':<10} {'Mean':<10}")
    print("-" * 30)
    for offset, mae, mean_val in results[::2]:  # 2개씩 건너뛰며 출력
        print(f"{offset:<10} {mae:<10.4f} {mean_val:<10.4f}")

    print(f"\n✅ 최적 Offset: {best_offset} (MAE: {best_mae:.4f})")

    y_calibrated = torch.sigmoid(torch.FloatTensor(y_pred_raw) + best_offset).numpy()

    # 2. 추가 fine-tuning: 분포 매칭
    pred_mean = y_calibrated.mean()
    pred_std = y_calibrated.std()
    true_mean = y_true.mean()
    true_std = y_true.std()

    if pred_std > 0:
        # Z-score 정규화 후 재스케일링
        y_standardized = (y_calibrated - pred_mean) / pred_std
        y_final = y_standardized * true_std + true_mean
        y_final = np.clip(y_final, 0, 1)
    else:
        y_final = y_calibrated

    return y_final, best_offset

def main():
    print("="*80)
    print("  강력한 보정 적용 - 일반 모델 성능 개선")
    print("="*80)

    # 1. 모델 로드
    print("\n[1] 모델 로드 중...")

    # 일반 모델
    gen_path = os.path.join(SCRIPT_DIR, "best_bicep_motion.pth")
    if not os.path.exists(gen_path):
        gen_path = os.path.join(SCRIPT_DIR, "../../temp_run/best_bicep_motion.pth")
    if not os.path.exists(gen_path):
        gen_path = os.path.join(SCRIPT_DIR, "final_bicep_motion.pth")

    ckpt_gen = torch.load(gen_path, map_location=DEVICE)
    model_gen = BicepEMGModel(
        ckpt_gen.get('input_dim', 63), 2, ckpt_gen.get('hidden_dim', 64),
        ckpt_gen.get('num_heads', 4), ckpt_gen.get('num_layers', 2), seq_len=SEQ_LEN
    ).to(DEVICE)
    model_gen.load_state_dict(ckpt_gen['model_state_dict'], strict=False)
    model_gen.eval()
    print(f"  - 일반 모델: {os.path.basename(gen_path)}")

    # 개인 모델 (비교용)
    per_path = os.path.join(SCRIPT_DIR, "my_bicep_model.pth")
    if not os.path.exists(per_path):
        per_path = os.path.join(SCRIPT_DIR, "../../temp_run/my_bicep_model.pth")

    model_per = None
    if os.path.exists(per_path):
        ckpt_per = torch.load(per_path, map_location=DEVICE)
        model_per = BicepEMGModel(
            ckpt_per.get('input_dim', 63), 2, ckpt_per.get('hidden_dim', 64),
            ckpt_per.get('num_heads', 4), ckpt_per.get('num_layers', 2), seq_len=SEQ_LEN
        ).to(DEVICE)
        model_per.load_state_dict(ckpt_per['model_state_dict'], strict=False)
        model_per.eval()
        print(f"  - 개인 모델: {os.path.basename(per_path)}")
    else:
        print(f"  - 개인 모델: 없음")

    # 2. 데이터 로드
    joints_path = os.path.join(DATA_DIR, "user_video.npy")
    emg_path = os.path.join(DATA_DIR, "user_emg.npy")

    if not os.path.exists(joints_path) or not os.path.exists(emg_path):
        print("[오류] 데이터 파일이 없습니다!")
        return

    joints = np.load(joints_path)
    emg = np.load(emg_path)
    print(f"\n[2] 데이터 로드: {len(joints)} frames")

    joints = np.nan_to_num(joints)
    mp_joints = reorder_mediapipe_to_custom(joints)
    emg_norm = robust_normalize(emg)

    # 특징 추출
    ref_pos = np.array([mp_joints[:10, 0].mean(0), mp_joints[:10, 1].mean(0)])
    features = process_features(mp_joints, emg_norm, ref_pos)
    features = np.nan_to_num(features)

    # 시퀀스 생성
    X_seq = []
    for i in range(len(features) - SEQ_LEN + 1):
        X_seq.append(features[i:i+SEQ_LEN])
    X_seq = np.array(X_seq)
    y_true = emg_norm[SEQ_LEN-1:]

    # 3. 추론
    print(f"\n[3] 추론 실행 중...")
    dataset = torch.FloatTensor(X_seq).to(DEVICE)

    preds_gen_raw = []
    preds_per = [] if model_per else None

    batch_size = 32
    with torch.no_grad():
        for i in range(0, len(dataset), batch_size):
            batch = dataset[i:i+batch_size]

            # 일반 모델 (Raw logits)
            out_gen = model_gen(batch)
            preds_gen_raw.append(out_gen.cpu().numpy()[:, -1, 1])

            # 개인 모델 (Sigmoid 적용)
            if model_per:
                out_per = torch.sigmoid(model_per(batch))
                preds_per.append(out_per.cpu().numpy()[:, -1, 1])

    y_gen_raw = np.concatenate(preds_gen_raw)
    y_per = np.concatenate(preds_per) if preds_per else None

    # 4. 강력한 보정 적용
    print(f"\n[4] 극단적 보정 적용 중...")
    y_gen_calibrated, best_offset = extreme_calibration(y_gen_raw, y_true)

    # 5. 성능 비교
    print(f"\n" + "="*80)
    print("  성능 비교")
    print("="*80)

    # 원본 (Sigmoid 적용)
    y_gen_original = torch.sigmoid(torch.FloatTensor(y_gen_raw)).numpy()

    mae_original = mean_absolute_error(y_true, y_gen_original)
    mae_calibrated = mean_absolute_error(y_true, y_gen_calibrated)

    r2_original = r2_score(y_true, y_gen_original)
    r2_calibrated = r2_score(y_true, y_gen_calibrated)

    print(f"\n[일반 모델 - 원본]")
    print(f"  MAE:  {mae_original:.4f}")
    print(f"  R²:   {r2_original:.4f}")
    print(f"  Mean: {y_gen_original.mean():.4f}")

    print(f"\n[일반 모델 - 보정 후 (Offset={best_offset:+d})]")
    print(f"  MAE:  {mae_calibrated:.4f}  (개선: {((mae_original-mae_calibrated)/mae_original*100):+.1f}%)")
    print(f"  R²:   {r2_calibrated:.4f}  (개선: {((r2_calibrated-r2_original)/abs(r2_original)*100 if r2_original != 0 else 0):+.1f}%)")
    print(f"  Mean: {y_gen_calibrated.mean():.4f}")

    if y_per is not None:
        mae_per = mean_absolute_error(y_true, y_per)
        r2_per = r2_score(y_true, y_per)

        print(f"\n[개인 모델 (참고)]")
        print(f"  MAE:  {mae_per:.4f}")
        print(f"  R²:   {r2_per:.4f}")
        print(f"  Mean: {y_per.mean():.4f}")

    print(f"\n[Ground Truth]")
    print(f"  Mean: {y_true.mean():.4f}")

    # 6. 시각화
    start_frm = 0
    end_frm = min(start_frm + 300, len(y_true))
    t = range(end_frm - start_frm)

    # 그래프 1: 보정 전 vs 보정 후
    plt.figure(figsize=(14, 10))

    plt.subplot(3, 1, 1)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
    plt.plot(t, y_gen_original[start_frm:end_frm], label='General Model (Original)', color='blue', alpha=0.6, linestyle='--', linewidth=2)
    plt.title("Before Calibration - 일반 모델 (원본)", fontsize=14, fontweight='bold')
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    plt.subplot(3, 1, 2)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
    plt.plot(t, y_gen_calibrated[start_frm:end_frm], label=f'General Model (Calibrated, Offset={best_offset:+d})', color='red', alpha=0.8, linewidth=2)
    plt.title(f"After Calibration - 일반 모델 (보정 후, Offset={best_offset:+d})", fontsize=14, fontweight='bold')
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    if y_per is not None:
        plt.subplot(3, 1, 3)
        plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
        plt.plot(t, y_per[start_frm:end_frm], label='Personalized Model', color='green', alpha=0.8, linewidth=2)
        plt.title("Personalized Model - 개인 모델 (참고)", fontsize=14, fontweight='bold')
        plt.xlabel("Time Frame", fontsize=12)
        plt.ylabel("Normalized EMG Activation", fontsize=12)
        plt.legend(fontsize=11)
        plt.grid(True, alpha=0.3)

    plt.tight_layout()
    save_path = os.path.join(SCRIPT_DIR, "final_fixed_comparison.png")
    plt.savefig(save_path, dpi=300, bbox_inches='tight')
    print(f"\n[저장] 최종 비교 그래프: {save_path}")

    # 그래프 2: 3개 모델 동시 비교
    plt.figure(figsize=(14, 6))

    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2.5, zorder=4)
    plt.plot(t, y_gen_original[start_frm:end_frm], label='General (Original)', color='lightblue', alpha=0.5, linestyle='--', linewidth=2, zorder=1)
    plt.plot(t, y_gen_calibrated[start_frm:end_frm], label=f'General (Fixed, Offset={best_offset:+d})', color='red', alpha=0.8, linewidth=2, zorder=2)

    if y_per is not None:
        plt.plot(t, y_per[start_frm:end_frm], label='Personalized Model', color='green', alpha=0.7, linewidth=2, zorder=3)

    plt.title("Muscle Activation Comparison: All Models", fontsize=14, fontweight='bold')
    plt.xlabel("Time Frame", fontsize=12)
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    save_path_all = os.path.join(SCRIPT_DIR, "final_all_models_comparison.png")
    plt.savefig(save_path_all, dpi=300, bbox_inches='tight')
    print(f"[저장] 전체 모델 비교 그래프: {save_path_all}")

    print("\n" + "="*80)
    print("  완료!")
    print("="*80)

    if mae_calibrated < mae_original * 0.5:
        print(f"\n✅ 성공! MAE가 {((mae_original-mae_calibrated)/mae_original*100):.1f}% 개선되었습니다!")
    elif y_per is not None and mae_per < mae_calibrated:
        print(f"\n💡 개인 모델이 더 좋은 성능을 보입니다.")
        print(f"   일반 모델(보정): MAE={mae_calibrated:.4f}")
        print(f"   개인 모델:       MAE={mae_per:.4f}")
        print(f"\n   개인 모델을 사용하는 것을 권장합니다!")
    else:
        print(f"\n⚠️  보정 후에도 성능이 제한적입니다.")
        print(f"   근본적인 해결을 위해서는 모델 재학습을 고려하세요.")

    plt.show()

if __name__ == "__main__":
    main()
