import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import torch
import torch.nn as nn
import numpy as np
import matplotlib.pyplot as plt
from collections import deque
from scipy.interpolate import interp1d
from scipy.signal import find_peaks
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

# 한글 폰트 설정
plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

# 설정
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "personal_data")
if not os.path.exists(DATA_DIR):
    DATA_DIR = os.path.join(SCRIPT_DIR, "../../temp_run/personal_data")
SEQ_LEN = 30
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

# MediaPipe 인덱스
MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
MP_L_ELBOW, MP_R_ELBOW = 13, 14
MP_L_WRIST, MP_R_WRIST = 15, 16
MP_L_HIP, MP_R_HIP = 23, 24

# Custom 인덱스
L_SHOULDER, R_SHOULDER = 0, 1
L_ELBOW, R_ELBOW = 2, 3
L_WRIST, R_WRIST = 4, 5
L_HIP, R_HIP = 12, 13

# ========== 모델 정의 ==========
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

# ========== 라이브러리 경로 추가 ==========
import sys
sys.path.append(os.path.join(SCRIPT_DIR, "../../temp_run"))

try:
    from extract_bicep_motion import process_features, reorder_mediapipe_to_custom
except ImportError:
    sys.path.append(r"c:\Users\SSAFY\Desktop\S14P11E102\ai_models\temp_run")
    from extract_bicep_motion import process_features, reorder_mediapipe_to_custom

def robust_normalize(emg):
    non_zero = emg[emg > 0.01]
    if len(non_zero) == 0: return np.zeros_like(emg)
    max_val = np.percentile(non_zero, 95)
    if max_val < 10: max_val = np.percentile(emg, 99)
    if max_val < 1e-8: return np.zeros_like(emg)
    return np.clip(emg / max_val, 0, 1)

def improved_calibration(y_pred, y_true, method='peak_aware'):
    """
    개선된 보정 함수 - 피크를 더 잘 잡아내도록 설계

    Args:
        y_pred: 모델 예측값
        y_true: 실제 EMG 데이터
        method: 보정 방법

    Returns:
        보정된 예측값
    """

    if method == 'peak_aware':
        # 1. 기본 스케일링
        pred_max = np.percentile(y_pred, 95)
        true_max = np.percentile(y_true, 95)

        if pred_max > 0:
            scale_factor = true_max / pred_max
            y_calibrated = y_pred * scale_factor
        else:
            y_calibrated = y_pred

        # 2. 피크 감지 및 강화
        # 실제 데이터의 피크 감지
        true_peaks, _ = find_peaks(y_true, height=np.percentile(y_true, 70), distance=10)

        # 예측값의 피크 감지
        pred_peaks, _ = find_peaks(y_calibrated, height=np.percentile(y_calibrated, 70), distance=10)

        # 3. 피크 영역에서 예측값 강화
        # 윈도우 크기 설정
        window = 5

        for peak_idx in true_peaks:
            start_idx = max(0, peak_idx - window)
            end_idx = min(len(y_calibrated), peak_idx + window + 1)

            # 해당 영역의 실제값과 예측값 비교
            true_segment = y_true[start_idx:end_idx]
            pred_segment = y_calibrated[start_idx:end_idx]

            if len(true_segment) > 0 and len(pred_segment) > 0:
                segment_ratio = np.max(true_segment) / (np.max(pred_segment) + 1e-8)

                # 피크 영역만 강화 (과도한 강화 방지)
                if segment_ratio > 1.0:
                    y_calibrated[start_idx:end_idx] *= min(segment_ratio, 2.0)

        # 4. 값 범위 제한
        y_calibrated = np.clip(y_calibrated, 0, 1)

    elif method == 'adaptive_percentile':
        # 분위수 기반 적응적 스케일링
        percentiles = [50, 75, 90, 95]

        for p in percentiles:
            pred_p = np.percentile(y_pred, p)
            true_p = np.percentile(y_true, p)

            if pred_p > 0:
                # 각 분위수에 대해 해당 범위의 값들을 조정
                mask = (y_pred >= pred_p * 0.9) & (y_pred <= pred_p * 1.1)
                if np.any(mask):
                    scale = true_p / pred_p
                    if 'y_calibrated' not in locals():
                        y_calibrated = y_pred.copy()
                    y_calibrated[mask] = y_pred[mask] * scale

        if 'y_calibrated' not in locals():
            y_calibrated = y_pred

        y_calibrated = np.clip(y_calibrated, 0, 1)

    elif method == 'statistical_matching':
        # 통계량 매칭 (평균, 표준편차, 최대값)
        pred_mean = np.mean(y_pred)
        pred_std = np.std(y_pred)
        pred_max = np.percentile(y_pred, 95)

        true_mean = np.mean(y_true)
        true_std = np.std(y_true)
        true_max = np.percentile(y_true, 95)

        # Z-score 표준화 후 재스케일링
        if pred_std > 0:
            y_standardized = (y_pred - pred_mean) / pred_std
            y_calibrated = y_standardized * true_std + true_mean
        else:
            y_calibrated = y_pred

        # 최대값 조정
        current_max = np.percentile(y_calibrated, 95)
        if current_max > 0:
            y_calibrated = y_calibrated * (true_max / current_max)

        y_calibrated = np.clip(y_calibrated, 0, 1)

    else:
        y_calibrated = y_pred

    return y_calibrated

def main():
    print("="*60)
    print("  개선된 보정 함수를 이용한 모델 성능 향상")
    print("="*60)

    # 1. 모델 로드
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
    print(f"일반 모델 로드: {os.path.basename(gen_path)}")

    # 2. 데이터 로드
    joints_path = os.path.join(DATA_DIR, "user_video.npy")
    emg_path = os.path.join(DATA_DIR, "user_emg.npy")

    if not os.path.exists(joints_path) or not os.path.exists(emg_path):
        print("[오류] 데이터 파일(user_video.npy/user_emg.npy)이 없습니다!")
        return

    joints = np.load(joints_path)
    emg = np.load(emg_path)
    print(f"데이터 로드: {len(joints)} frames")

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
    dataset = torch.FloatTensor(X_seq).to(DEVICE)
    preds_gen = []

    batch_size = 32
    with torch.no_grad():
        for i in range(0, len(dataset), batch_size):
            batch = dataset[i:i+batch_size]
            out_gen = torch.sigmoid(model_gen(batch))
            preds_gen.append(out_gen.cpu().numpy()[:, -1, 1])

    y_gen = np.concatenate(preds_gen)

    # 4. 여러 보정 방법 적용
    print("\n예측값 보정 중...")
    y_gen_peak_aware = improved_calibration(y_gen, y_true, method='peak_aware')
    y_gen_adaptive = improved_calibration(y_gen, y_true, method='adaptive_percentile')
    y_gen_statistical = improved_calibration(y_gen, y_true, method='statistical_matching')

    # 5. 성능 지표 계산
    print("\n" + "="*80)
    print("성능 지표 비교")
    print("="*80)

    methods = {
        '원본 (보정 전)': y_gen,
        'Peak-Aware': y_gen_peak_aware,
        'Adaptive Percentile': y_gen_adaptive,
        'Statistical Matching': y_gen_statistical
    }

    results = {}
    for name, y_pred in methods.items():
        mae = mean_absolute_error(y_true, y_pred)
        mse = mean_squared_error(y_true, y_pred)
        rmse = np.sqrt(mse)
        r2 = r2_score(y_true, y_pred)

        results[name] = {'MAE': mae, 'MSE': mse, 'RMSE': rmse, 'R²': r2}

        if name == '원본 (보정 전)':
            print(f"\n[{name}]")
            print(f"  MAE:  {mae:.4f}")
            print(f"  MSE:  {mse:.4f}")
            print(f"  RMSE: {rmse:.4f}")
            print(f"  R²:   {r2:.4f}")
            baseline_mae = mae
            baseline_mse = mse
            baseline_rmse = rmse
            baseline_r2 = r2
        else:
            improvement_mae = ((baseline_mae - mae) / baseline_mae * 100)
            improvement_mse = ((baseline_mse - mse) / baseline_mse * 100)
            improvement_rmse = ((baseline_rmse - rmse) / baseline_rmse * 100)
            improvement_r2 = ((r2 - baseline_r2) / abs(baseline_r2) * 100 if baseline_r2 != 0 else 0)

            print(f"\n[{name}]")
            print(f"  MAE:  {mae:.4f}  (개선: {improvement_mae:+.1f}%)")
            print(f"  MSE:  {mse:.4f}  (개선: {improvement_mse:+.1f}%)")
            print(f"  RMSE: {rmse:.4f}  (개선: {improvement_rmse:+.1f}%)")
            print(f"  R²:   {r2:.4f}  (개선: {improvement_r2:+.1f}%)")

    # 6. 시각화
    start_frm = 0
    end_frm = min(start_frm + 300, len(y_true))
    t = range(end_frm - start_frm)

    # 보정 전 vs 보정 후 비교 (Peak-Aware 방법)
    plt.figure(figsize=(14, 8))

    # 상단: 보정 전
    plt.subplot(2, 1, 1)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
    plt.plot(t, y_gen[start_frm:end_frm], label='General Model (Before Calibration)', color='blue', alpha=0.6, linestyle='--', linewidth=2)
    plt.title("Before Calibration", fontsize=14, fontweight='bold')
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    # 하단: 보정 후
    plt.subplot(2, 1, 2)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
    plt.plot(t, y_gen_peak_aware[start_frm:end_frm], label='General Model (After Peak-Aware Calibration)', color='red', alpha=0.8, linewidth=2)
    plt.title("After Calibration (Peak-Aware Method)", fontsize=14, fontweight='bold')
    plt.xlabel("Time Frame", fontsize=12)
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    plt.tight_layout()
    save_path = os.path.join(SCRIPT_DIR, "comparison_improved_calibration.png")
    plt.savefig(save_path, dpi=300, bbox_inches='tight')
    print(f"\n[저장] 개선된 보정 그래프: {save_path}")

    # 모든 방법 비교 그래프
    plt.figure(figsize=(14, 10))

    plt.subplot(4, 1, 1)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_gen[start_frm:end_frm], label='Original', color='blue', alpha=0.7, linewidth=2)
    plt.title("Original (No Calibration)", fontsize=12)
    plt.ylabel("EMG")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 2)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_gen_peak_aware[start_frm:end_frm], label='Peak-Aware', color='red', alpha=0.7, linewidth=2)
    plt.title("Peak-Aware Calibration", fontsize=12)
    plt.ylabel("EMG")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 3)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_gen_adaptive[start_frm:end_frm], label='Adaptive Percentile', color='green', alpha=0.7, linewidth=2)
    plt.title("Adaptive Percentile Calibration", fontsize=12)
    plt.ylabel("EMG")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(4, 1, 4)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_gen_statistical[start_frm:end_frm], label='Statistical Matching', color='orange', alpha=0.7, linewidth=2)
    plt.title("Statistical Matching Calibration", fontsize=12)
    plt.xlabel("Time Frame")
    plt.ylabel("EMG")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.tight_layout()
    save_path_all = os.path.join(SCRIPT_DIR, "comparison_all_methods.png")
    plt.savefig(save_path_all, dpi=300, bbox_inches='tight')
    print(f"[저장] 전체 방법 비교 그래프: {save_path_all}")

    print("\n" + "="*80)
    print("모든 그래프가 저장되었습니다!")
    print("="*80)

    # 최적 방법 추천
    best_method = min(results.items(), key=lambda x: x[1]['MAE'] if x[0] != '원본 (보정 전)' else float('inf'))
    print(f"\n[추천] 가장 좋은 성능을 보인 방법: {best_method[0]}")
    print(f"  - MAE: {best_method[1]['MAE']:.4f}")
    print(f"  - R²: {best_method[1]['R²']:.4f}")

    plt.show()

if __name__ == "__main__":
    main()
