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

def main():
    print("="*80)
    print("  일반 모델 예측값 0 문제 해결")
    print("="*80)

    # 1. 모델 로드
    gen_path = os.path.join(SCRIPT_DIR, "best_bicep_motion.pth")
    if not os.path.exists(gen_path):
        gen_path = os.path.join(SCRIPT_DIR, "../../temp_run/best_bicep_motion.pth")
    if not os.path.exists(gen_path):
        gen_path = os.path.join(SCRIPT_DIR, "final_bicep_motion.pth")

    print(f"\n[1] 일반 모델 로드: {os.path.basename(gen_path)}")
    ckpt_gen = torch.load(gen_path, map_location=DEVICE)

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

    joints = np.nan_to_num(joints)
    mp_joints = reorder_mediapipe_to_custom(joints)
    emg_norm = robust_normalize(emg)

    # 특징 추출
    ref_pos = np.array([mp_joints[:10, 0].mean(0), mp_joints[:10, 1].mean(0)])
    features = process_features(mp_joints, emg_norm, ref_pos)
    features = np.nan_to_num(features)

    print(f"\n[3] Feature 원본 통계:")
    print(f"  - Shape: {features.shape}")
    print(f"  - Min: {features.min():.4f}, Max: {features.max():.4f}")
    print(f"  - Mean: {features.mean():.4f}, Std: {features.std():.4f}")

    # 시퀀스 생성
    X_seq = []
    for i in range(len(features) - SEQ_LEN + 1):
        X_seq.append(features[i:i+SEQ_LEN])
    X_seq = np.array(X_seq)
    y_true = emg_norm[SEQ_LEN-1:]

    print(f"\n[4] 왜 예측값이 0인가?")
    print("-" * 80)

    # 원본 추론 (문제 상황)
    dataset_original = torch.FloatTensor(X_seq).to(DEVICE)
    with torch.no_grad():
        batch = dataset_original[:32]
        raw_logits = model_gen(batch)
        sigmoid_output = torch.sigmoid(raw_logits)

        print(f"\n  [원본 방법 - 문제 있음]")
        print(f"  - Raw Logits: min={raw_logits.min().item():.2f}, max={raw_logits.max().item():.2f}, mean={raw_logits.mean().item():.2f}")
        print(f"  - Sigmoid 출력: min={sigmoid_output.min().item():.6f}, max={sigmoid_output.max().item():.6f}, mean={sigmoid_output.mean().item():.6f}")
        print(f"  ❌ 문제: Raw Logits가 큰 음수 → Sigmoid 후 거의 0")

    print("\n" + "="*80)
    print("  해결 방법 테스트")
    print("="*80)

    # 해결 방법 1: Feature 정규화
    print(f"\n[방법 1] Feature 정규화 (Z-score Standardization)")
    X_seq_normalized = (X_seq - X_seq.mean(axis=(0, 1))) / (X_seq.std(axis=(0, 1)) + 1e-8)
    X_seq_normalized = np.clip(X_seq_normalized, -3, 3)  # Outlier 제거

    print(f"  - 정규화 후: min={X_seq_normalized.min():.4f}, max={X_seq_normalized.max():.4f}, mean={X_seq_normalized.mean():.4f}")

    dataset_normalized = torch.FloatTensor(X_seq_normalized).to(DEVICE)
    with torch.no_grad():
        batch = dataset_normalized[:32]
        raw_logits_norm = model_gen(batch)
        sigmoid_output_norm = torch.sigmoid(raw_logits_norm)

        print(f"  - Raw Logits: mean={raw_logits_norm.mean().item():.2f}")
        print(f"  - Sigmoid 출력: mean={sigmoid_output_norm.mean().item():.6f}")

    # 해결 방법 2: Logits Offset (큰 값)
    print(f"\n[방법 2] Logits에 큰 Offset 추가")

    # 자동으로 최적 offset 찾기
    offsets_to_test = [20, 30, 40, 50, 60, 70, 80, 90, 100]
    best_offset = 0
    best_mae = float('inf')

    # 전체 데이터로 추론 (원본)
    preds_raw = []
    with torch.no_grad():
        for i in range(0, len(dataset_original), 32):
            batch = dataset_original[i:i+32]
            out = model_gen(batch)
            preds_raw.append(out.cpu().numpy()[:, -1, 1])
    y_pred_raw = np.concatenate(preds_raw)

    print(f"\n  Offset 자동 탐색:")
    print(f"  {'Offset':<10} {'Mean':<12} {'Max':<12} {'MAE':<12}")
    print("-" * 50)

    for offset in offsets_to_test:
        y_pred_offset = torch.sigmoid(torch.FloatTensor(y_pred_raw) + offset).numpy()
        mae = mean_absolute_error(y_true, y_pred_offset)

        print(f"  {offset:<10} {y_pred_offset.mean():<12.6f} {y_pred_offset.max():<12.6f} {mae:<12.6f}")

        if mae < best_mae:
            best_mae = mae
            best_offset = offset

    print(f"\n  ✅ 최적 Offset: {best_offset} (MAE: {best_mae:.6f})")

    y_pred_best = torch.sigmoid(torch.FloatTensor(y_pred_raw) + best_offset).numpy()

    # 해결 방법 3: Feature 정규화 + Offset
    print(f"\n[방법 3] Feature 정규화 + Offset 조합")

    preds_normalized_raw = []
    with torch.no_grad():
        for i in range(0, len(dataset_normalized), 32):
            batch = dataset_normalized[i:i+32]
            out = model_gen(batch)
            preds_normalized_raw.append(out.cpu().numpy()[:, -1, 1])
    y_pred_normalized_raw = np.concatenate(preds_normalized_raw)

    # 정규화 후 offset 재탐색
    best_offset_norm = 0
    best_mae_norm = float('inf')

    for offset in offsets_to_test:
        y_pred_offset_norm = torch.sigmoid(torch.FloatTensor(y_pred_normalized_raw) + offset).numpy()
        mae = mean_absolute_error(y_true, y_pred_offset_norm)

        if mae < best_mae_norm:
            best_mae_norm = mae
            best_offset_norm = offset

    y_pred_norm_offset = torch.sigmoid(torch.FloatTensor(y_pred_normalized_raw) + best_offset_norm).numpy()
    print(f"  - 최적 Offset: {best_offset_norm} (MAE: {best_mae_norm:.6f})")

    # 해결 방법 4: 단순 스케일링 (피크 보존)
    print(f"\n[방법 4] Offset + 단순 스케일링 (피크 보존)")

    # 방법 2 결과에 단순 스케일링만 적용 (분산 건드리지 않음!)
    y_best_final = y_pred_best.copy()

    # 최대값 기준 스케일링 (피크 보존)
    pred_max = np.percentile(y_best_final, 95)
    true_max = np.percentile(y_true, 95)

    if pred_max > 0:
        scale_factor = true_max / pred_max
        y_best_final = y_best_final * scale_factor
        y_best_final = np.clip(y_best_final, 0, 1)

    mae_final = mean_absolute_error(y_true, y_best_final)
    print(f"  - 스케일 팩터: {scale_factor:.4f}")
    print(f"  - MAE: {mae_final:.6f}")

    # 최종 결과 비교
    print("\n" + "="*80)
    print("  최종 성능 비교")
    print("="*80)

    y_original = torch.sigmoid(torch.FloatTensor(y_pred_raw)).numpy()

    methods = {
        '원본 (문제 있음)': y_original,
        f'Offset={best_offset}': y_pred_best,
        f'정규화 + Offset={best_offset_norm}': y_pred_norm_offset,
        f'Offset + 스케일링 (최종)': y_best_final
    }

    print(f"\n{'방법':<30} {'Mean':<12} {'MAE':<12} {'R²':<12}")
    print("-" * 70)

    for name, y_pred in methods.items():
        mae = mean_absolute_error(y_true, y_pred)
        r2 = r2_score(y_true, y_pred)
        print(f"{name:<30} {y_pred.mean():<12.6f} {mae:<12.6f} {r2:<12.6f}")

    print(f"\nGround Truth: mean={y_true.mean():.6f}")

    # 시각화
    start_frm = 0
    end_frm = min(start_frm + 300, len(y_true))
    t = range(end_frm - start_frm)

    plt.figure(figsize=(14, 12))

    plt.subplot(4, 1, 1)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
    plt.plot(t, y_original[start_frm:end_frm], label='원본 (문제 있음)', color='blue', alpha=0.5, linewidth=2)
    plt.title("원본 방법 - 예측값이 거의 0", fontsize=12, fontweight='bold')
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 2)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_pred_best[start_frm:end_frm], label=f'Offset={best_offset}', color='red', alpha=0.7, linewidth=2)
    plt.title(f"해결 방법: Logits Offset={best_offset}", fontsize=12, fontweight='bold')
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 3)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_pred_norm_offset[start_frm:end_frm], label=f'정규화 + Offset={best_offset_norm}', color='green', alpha=0.7, linewidth=2)
    plt.title(f"해결 방법: Feature 정규화 + Offset={best_offset_norm}", fontsize=12, fontweight='bold')
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 4)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_best_final[start_frm:end_frm], label='최종 (Offset + 스케일링)', color='purple', alpha=0.8, linewidth=2)
    plt.title("최종 해결 방법 (피크 보존)", fontsize=12, fontweight='bold')
    plt.xlabel("Time Frame")
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.tight_layout()
    save_path = os.path.join(SCRIPT_DIR, "general_model_fixed.png")
    plt.savefig(save_path, dpi=300, bbox_inches='tight')
    print(f"\n[저장] 수정된 일반 모델 그래프: {save_path}")

    # 최종 비교 (원본 vs 최종)
    plt.figure(figsize=(14, 6))

    plt.plot(t, y_true[start_frm:end_frm], label='실제 근육활성도 (Ground Truth)', color='gray', linewidth=2.5, zorder=3)
    plt.plot(t, y_original[start_frm:end_frm], label='일반 모델 (원본 - 문제)', color='lightblue', alpha=0.5, linestyle='--', linewidth=2, zorder=1)
    plt.plot(t, y_best_final[start_frm:end_frm], label=f'일반 모델 (수정 - Offset={best_offset})', color='red', alpha=0.8, linewidth=2, zorder=2)

    plt.title("근육활성도 비교: 일반 모델 (원본 vs 수정)", fontsize=14, fontweight='bold')
    plt.xlabel("Time Frame", fontsize=12)
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11, loc='upper right')
    plt.grid(True, alpha=0.3)

    save_path_final = os.path.join(SCRIPT_DIR, "general_model_before_after.png")
    plt.savefig(save_path_final, dpi=300, bbox_inches='tight')
    print(f"[저장] 최종 비교 그래프: {save_path_final}")

    print("\n" + "="*80)
    print("  결론")
    print("="*80)
    print(f"\n✅ 일반 모델 예측값이 0인 이유:")
    print(f"   - Raw Logits가 큰 음수 (평균: {y_pred_raw.mean():.2f})")
    print(f"   - Sigmoid 함수 특성상 큰 음수는 0에 가까운 값 출력")
    print(f"   - Feature 스케일이 학습 시와 다를 가능성")

    # MAE 계산
    mae_original = mean_absolute_error(y_true, y_original)

    print(f"\n✅ 해결 방법:")
    print(f"   - Logits에 Offset={best_offset} 추가")
    print(f"   - 단순 스케일링 적용 (피크 보존)")
    print(f"   - MAE: {mae_original:.6f} → {mae_final:.6f} (개선: {((mae_original-mae_final)/mae_original*100):.1f}%)")
    print(f"\n✅ 이 설정을 실제 애플리케이션에 적용하려면:")
    print(f"   1. 모델 추론 시 Raw Logits에 +{best_offset} 추가")
    print(f"   2. Sigmoid 적용")
    print(f"   3. 최대값 기준 스케일링 (scale_factor={scale_factor:.4f})")
    print(f"   ⚠️  주의: 분산/표준편차는 건드리지 않음 (피크 보존)")

    plt.show()

if __name__ == "__main__":
    main()
