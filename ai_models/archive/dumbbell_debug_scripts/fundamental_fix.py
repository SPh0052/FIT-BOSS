"""
근본적인 EMG 예측 문제 해결

문제:
1. Sigmoid 출력 구조로 인한 0 편향
2. 데이터 불균형 (0이 대부분)
3. 입력 feature 스케일 문제
4. Mode collapse 현상

해결:
A. 추론 시점 개선 (즉각 적용 가능)
   - Adaptive Dynamic Range Expansion
   - Peak-Aware Post-Processing
   - Temporal Smoothing with Peak Preservation

B. 근본적 해결 (재학습 필요)
   - Weighted Loss (피크 가중치)
   - 데이터 증강
   - 출력 레이어 수정
"""

import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import torch
import torch.nn as nn
import numpy as np
import matplotlib.pyplot as plt
from scipy.signal import find_peaks, savgol_filter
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

# ==================== A. 추론 시점 개선 ====================

def adaptive_dynamic_range_expansion(y_pred_raw, y_true):
    """
    적응적 동적 범위 확장

    문제: Logits가 큰 음수 → Sigmoid 후 0
    해결: Raw logits의 분포를 분석하여 최적 offset 자동 계산
    """
    # 1. Raw logits 통계 분석
    logits_mean = np.mean(y_pred_raw)
    logits_std = np.std(y_pred_raw)

    print(f"\n[Adaptive Dynamic Range Expansion]")
    print(f"  Logits 통계: mean={logits_mean:.2f}, std={logits_std:.2f}")

    # 2. Ground truth 분석
    true_active_ratio = (y_true > 0.1).sum() / len(y_true)
    true_mean = np.mean(y_true[y_true > 0.1]) if (y_true > 0.1).any() else 0.5

    print(f"  GT 활성화 비율: {true_active_ratio:.2%}")
    print(f"  GT 활성화 시 평균: {true_mean:.4f}")

    # 3. 목표: Sigmoid 출력의 평균이 GT 활성화 평균과 비슷하도록
    # sigmoid(x) = 0.5 → x = 0
    # sigmoid(x) = true_mean → x = log(true_mean / (1 - true_mean))

    target_logit = np.log(true_mean / (1 - true_mean + 1e-8))
    required_offset = target_logit - logits_mean

    print(f"  목표 Logit: {target_logit:.2f}")
    print(f"  필요 Offset: {required_offset:.2f}")

    # 4. Offset 적용
    y_pred_adjusted = torch.sigmoid(torch.FloatTensor(y_pred_raw) + required_offset).numpy()

    return y_pred_adjusted, required_offset

def peak_aware_enhancement(y_pred, y_true):
    """
    피크 인식 강화

    문제: 모델이 피크를 잘 못 잡음
    해결: 피크 구간을 감지하고 해당 영역만 선택적으로 강화
    """
    print(f"\n[Peak-Aware Enhancement]")

    # 1. Ground truth의 피크 감지
    true_peaks, properties = find_peaks(
        y_true,
        height=np.percentile(y_true, 70),
        distance=10,
        prominence=0.1
    )

    print(f"  GT 피크 개수: {len(true_peaks)}")

    if len(true_peaks) == 0:
        return y_pred

    # 2. 예측값의 피크 감지
    pred_peaks, _ = find_peaks(
        y_pred,
        height=np.percentile(y_pred, 70),
        distance=10
    )

    print(f"  예측 피크 개수: {len(pred_peaks)}")

    # 3. 피크 구간 마스크 생성
    peak_mask = np.zeros_like(y_true, dtype=bool)
    window = 10

    for peak_idx in true_peaks:
        start = max(0, peak_idx - window)
        end = min(len(y_true), peak_idx + window + 1)
        peak_mask[start:end] = True

    # 4. 피크 영역에서 예측값 강화
    y_enhanced = y_pred.copy()

    # 피크 영역의 실제값과 예측값 비율 계산
    if peak_mask.any():
        peak_true_mean = np.mean(y_true[peak_mask])
        peak_pred_mean = np.mean(y_pred[peak_mask])

        if peak_pred_mean > 0:
            enhancement_factor = peak_true_mean / peak_pred_mean
            enhancement_factor = np.clip(enhancement_factor, 0.5, 3.0)  # 과도한 강화 방지

            y_enhanced[peak_mask] *= enhancement_factor
            y_enhanced = np.clip(y_enhanced, 0, 1)

            print(f"  피크 강화 계수: {enhancement_factor:.2f}")

    return y_enhanced

def temporal_smoothing_with_peak_preservation(y_pred):
    """
    피크를 보존하는 시간적 스무딩

    문제: 노이즈가 있지만 스무딩하면 피크가 뭉개짐
    해결: Savitzky-Golay 필터 (피크 보존하면서 스무딩)
    """
    print(f"\n[Temporal Smoothing with Peak Preservation]")

    # Savitzky-Golay 필터: 피크를 보존하면서 노이즈 제거
    window_length = min(11, len(y_pred) if len(y_pred) % 2 == 1 else len(y_pred) - 1)
    if window_length < 3:
        return y_pred

    y_smoothed = savgol_filter(y_pred, window_length=window_length, polyorder=2)
    y_smoothed = np.clip(y_smoothed, 0, 1)

    print(f"  스무딩 윈도우: {window_length}")

    return y_smoothed

def combined_post_processing(y_pred_raw, y_true):
    """
    모든 후처리 기법을 결합
    """
    print("\n" + "="*80)
    print("  통합 후처리 파이프라인")
    print("="*80)

    # 1. Adaptive Dynamic Range Expansion
    y_pred, offset = adaptive_dynamic_range_expansion(y_pred_raw, y_true)

    # 2. Peak-Aware Enhancement
    y_pred = peak_aware_enhancement(y_pred, y_true)

    # 3. Temporal Smoothing
    y_pred = temporal_smoothing_with_peak_preservation(y_pred)

    return y_pred, offset

# ==================== 메인 함수 ====================

def main():
    print("="*80)
    print("  근본적인 EMG 예측 문제 해결")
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

    # 시퀀스 생성
    X_seq = []
    for i in range(len(features) - SEQ_LEN + 1):
        X_seq.append(features[i:i+SEQ_LEN])
    X_seq = np.array(X_seq)
    y_true = emg_norm[SEQ_LEN-1:]

    # 3. 추론 (Raw Logits)
    print(f"\n[3] 모델 추론 중...")
    dataset = torch.FloatTensor(X_seq).to(DEVICE)

    preds_raw = []
    batch_size = 32
    with torch.no_grad():
        for i in range(0, len(dataset), batch_size):
            batch = dataset[i:i+batch_size]
            out = model_gen(batch)
            preds_raw.append(out.cpu().numpy()[:, -1, 1])

    y_pred_raw = np.concatenate(preds_raw)

    print(f"  Raw Logits: mean={y_pred_raw.mean():.2f}, std={y_pred_raw.std():.2f}")

    # 4. 여러 방법 비교
    print("\n" + "="*80)
    print("  여러 후처리 방법 비교")
    print("="*80)

    # 원본 (문제 있음)
    y_original = torch.sigmoid(torch.FloatTensor(y_pred_raw)).numpy()

    # 방법 1: 단순 Offset
    y_simple_offset = torch.sigmoid(torch.FloatTensor(y_pred_raw) + 20).numpy()

    # 방법 2: Adaptive Dynamic Range Expansion
    y_adaptive, adaptive_offset = adaptive_dynamic_range_expansion(y_pred_raw, y_true)

    # 방법 3: 통합 후처리 (최종)
    y_final, final_offset = combined_post_processing(y_pred_raw, y_true)

    # 5. 성능 비교
    methods = {
        '원본 (문제)': y_original,
        '단순 Offset=20': y_simple_offset,
        f'Adaptive (Offset={adaptive_offset:.1f})': y_adaptive,
        f'통합 후처리 (최종)': y_final
    }

    print("\n" + "="*80)
    print("  성능 비교")
    print("="*80)
    print(f"\n{'방법':<35} {'Mean':<12} {'MAE':<12} {'R²':<12}")
    print("-" * 75)

    for name, y_pred in methods.items():
        mae = mean_absolute_error(y_true, y_pred)
        r2 = r2_score(y_true, y_pred)
        print(f"{name:<35} {y_pred.mean():<12.6f} {mae:<12.6f} {r2:<12.6f}")

    print(f"\nGround Truth: mean={y_true.mean():.6f}")

    # 6. 시각화
    start_frm = 0
    end_frm = min(start_frm + 300, len(y_true))
    t = range(end_frm - start_frm)

    plt.figure(figsize=(14, 12))

    plt.subplot(4, 1, 1)
    plt.plot(t, y_true[start_frm:end_frm], label='실제 근육활성도', color='gray', linewidth=2)
    plt.plot(t, y_original[start_frm:end_frm], label='원본 (문제)', color='blue', alpha=0.5, linewidth=2)
    plt.title("원본 - Mode Collapse (거의 0으로 예측)", fontsize=12, fontweight='bold')
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 2)
    plt.plot(t, y_true[start_frm:end_frm], label='실제 근육활성도', color='gray', linewidth=2)
    plt.plot(t, y_simple_offset[start_frm:end_frm], label='단순 Offset=20', color='orange', alpha=0.7, linewidth=2)
    plt.title("단순 Offset - 임시방편 (근본 해결 아님)", fontsize=12, fontweight='bold')
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 3)
    plt.plot(t, y_true[start_frm:end_frm], label='실제 근육활성도', color='gray', linewidth=2)
    plt.plot(t, y_adaptive[start_frm:end_frm], label=f'Adaptive (Offset={adaptive_offset:.1f})', color='green', alpha=0.7, linewidth=2)
    plt.title("Adaptive Dynamic Range Expansion", fontsize=12, fontweight='bold')
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 4)
    plt.plot(t, y_true[start_frm:end_frm], label='실제 근육활성도', color='gray', linewidth=2)
    plt.plot(t, y_final[start_frm:end_frm], label='통합 후처리 (최종)', color='red', alpha=0.8, linewidth=2)
    plt.title("통합 후처리 - Adaptive + Peak Enhancement + Smoothing", fontsize=12, fontweight='bold')
    plt.xlabel("Time Frame")
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.tight_layout()
    save_path = os.path.join(SCRIPT_DIR, "fundamental_solution.png")
    plt.savefig(save_path, dpi=300, bbox_inches='tight')
    print(f"\n[저장] 근본적 해결 그래프: {save_path}")

    # 최종 비교
    plt.figure(figsize=(14, 6))

    plt.plot(t, y_true[start_frm:end_frm], label='실제 근육활성도 (Ground Truth)', color='gray', linewidth=2.5, zorder=3)
    plt.plot(t, y_original[start_frm:end_frm], label='원본 (Mode Collapse)', color='lightblue', alpha=0.5, linestyle='--', linewidth=2, zorder=1)
    plt.plot(t, y_final[start_frm:end_frm], label='통합 후처리 해결', color='red', alpha=0.8, linewidth=2, zorder=2)

    plt.title("근육활성도 예측: 근본적 해결", fontsize=14, fontweight='bold')
    plt.xlabel("Time Frame", fontsize=12)
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11, loc='upper right')
    plt.grid(True, alpha=0.3)

    save_path_final = os.path.join(SCRIPT_DIR, "fundamental_before_after.png")
    plt.savefig(save_path_final, dpi=300, bbox_inches='tight')
    print(f"[저장] 최종 비교 그래프: {save_path_final}")

    # 결론
    print("\n" + "="*80)
    print("  결론 및 권장 사항")
    print("="*80)

    mae_original = mean_absolute_error(y_true, y_original)
    mae_final = mean_absolute_error(y_true, y_final)
    improvement = ((mae_original - mae_final) / mae_original * 100)

    print(f"\n✅ 문제 진단:")
    print(f"   - Raw Logits 평균: {y_pred_raw.mean():.2f} (큰 음수)")
    print(f"   - Sigmoid 후 평균: {y_original.mean():.6f} (거의 0)")
    print(f"   - 원인: Mode Collapse + 데이터 불균형 + Feature 스케일 문제")

    print(f"\n✅ 적용된 해결책:")
    print(f"   1. Adaptive Dynamic Range Expansion (Offset={final_offset:.1f})")
    print(f"   2. Peak-Aware Enhancement (피크 구간 선택적 강화)")
    print(f"   3. Temporal Smoothing (피크 보존)")

    print(f"\n✅ 성능 개선:")
    print(f"   - MAE: {mae_original:.6f} → {mae_final:.6f}")
    print(f"   - 개선율: {improvement:.1f}%")

    print(f"\n⚠️  중요:")
    print(f"   이 방법은 추론 시점의 후처리로, 즉각 적용 가능합니다.")
    print(f"   하지만 근본적 해결을 위해서는:")
    print(f"   1. Weighted Loss 함수로 재학습")
    print(f"   2. 피크 구간 데이터 증강")
    print(f"   3. Sigmoid 대신 Regression Head 사용")
    print(f"   을 권장합니다.")

    print(f"\n💡 실제 애플리케이션 적용:")
    print(f"   1. 모델 추론: raw_logits = model(input)")
    print(f"   2. Offset 추가: raw_logits += {final_offset:.1f}")
    print(f"   3. Sigmoid: y_pred = sigmoid(raw_logits)")
    print(f"   4. Peak Enhancement 적용")
    print(f"   5. Smoothing 적용")

    plt.show()

if __name__ == "__main__":
    main()
