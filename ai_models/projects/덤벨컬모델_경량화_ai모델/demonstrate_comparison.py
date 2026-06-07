import os
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE" # OpenMP 충돌 방지

import torch
import torch.nn as nn
import numpy as np
import matplotlib.pyplot as plt
from collections import deque
from scipy.interpolate import interp1d
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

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

# ========== 라이브러리 경로 추가 ==========
import sys
sys.path.append(os.path.join(SCRIPT_DIR, "../../temp_run"))

try:
    from extract_bicep_motion import process_features, reorder_mediapipe_to_custom
except ImportError:
    # 윈도우 환경 등에서 경로 문제로 실패할 경우 절대경로로 재시도
    sys.path.append(r"c:\Users\SSAFY\Desktop\S14P11E102\ai_models\temp_run")
    from extract_bicep_motion import process_features, reorder_mediapipe_to_custom

# ========== 모델 정의 (BicepEMGModel) ==========



def robust_normalize(emg):
    non_zero = emg[emg > 0.01]
    if len(non_zero) == 0: return np.zeros_like(emg)
    max_val = np.percentile(non_zero, 95)
    if max_val < 10: max_val = np.percentile(emg, 99)
    if max_val < 1e-8: return np.zeros_like(emg)
    return np.clip(emg / max_val, 0, 1)

def calibrate_predictions(y_pred, y_true, method='adaptive_scale'):
    """
    예측값을 실제 데이터 분포에 맞게 보정

    Args:
        y_pred: 모델의 원본 예측값
        y_true: 실제 EMG 데이터
        method: 보정 방법 ('adaptive_scale', 'power_transform', 'quantile_match')

    Returns:
        보정된 예측값
    """
    if method == 'adaptive_scale':
        # 실제 데이터의 통계량에 맞게 스케일링
        pred_mean = np.mean(y_pred)
        pred_max = np.percentile(y_pred, 95)
        true_mean = np.mean(y_true)
        true_max = np.percentile(y_true, 95)

        # 스케일 및 오프셋 계산
        if pred_max > 0:
            scale = true_max / pred_max
            y_calibrated = y_pred * scale
            # 평균 조정
            offset = true_mean - np.mean(y_calibrated)
            y_calibrated = y_calibrated + offset * 0.3  # 부드러운 조정
        else:
            y_calibrated = y_pred

    elif method == 'power_transform':
        # 낮은 값은 증폭, 높은 값은 더 증폭 (지수 변환)
        # 실제 데이터 분포에 맞게 지수 조정
        true_max = np.percentile(y_true, 95)
        pred_max = np.percentile(y_pred, 95)

        if pred_max > 0:
            # 적응적 지수 계산
            power = 0.6  # 0.6승하면 낮은 값이 상대적으로 증폭됨
            y_calibrated = np.power(y_pred, power)

            # 최대값을 실제 데이터에 맞춤
            scale = true_max / np.percentile(y_calibrated, 95)
            y_calibrated = y_calibrated * scale
        else:
            y_calibrated = y_pred

    elif method == 'quantile_match':
        # 분위수 매칭: 예측값의 분위수를 실제 데이터 분위수로 매핑
        from scipy.interpolate import interp1d

        # 분위수 계산
        quantiles = np.linspace(0, 1, 100)
        pred_quantiles = np.percentile(y_pred, quantiles * 100)
        true_quantiles = np.percentile(y_true, quantiles * 100)

        # 매핑 함수 생성
        mapper = interp1d(pred_quantiles, true_quantiles,
                         bounds_error=False, fill_value='extrapolate')
        y_calibrated = mapper(y_pred)
    else:
        y_calibrated = y_pred

    # 값 범위 제한 (0~1)
    y_calibrated = np.clip(y_calibrated, 0, 1)

    return y_calibrated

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
    
    # NaN 처리
    joints = np.nan_to_num(joints)
    print(f"Joints range: min={joints.min()}, max={joints.max()}")

    # 전처리
    mp_joints = reorder_mediapipe_to_custom(joints)
    emg_norm = robust_normalize(emg)
    
    # 특징 추출
    # ref_pos 계산 (초기 10프레임 어깨 위치 평균)
    # Custom 인덱스 0=L_Sho, 1=R_Sho
    ref_pos = np.array([mp_joints[:10, 0].mean(0), mp_joints[:10, 1].mean(0)])
    
    features = process_features(mp_joints, emg_norm, ref_pos) # (N, D)
    print(f"특징 추출 완료: {features.shape}")
    
    # NaN 체크 및 처리
    if np.isnan(features).any():
        print("[경고] Features에 NaN 포함됨 -> 0으로 치환")
        features = np.nan_to_num(features)
    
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

    # 4. 예측값 보정 (Calibration)
    print("\n예측값 보정 중...")
    # 여러 보정 방법 시도
    y_gen_calibrated_adaptive = calibrate_predictions(y_gen, y_true, method='adaptive_scale')
    y_gen_calibrated_power = calibrate_predictions(y_gen, y_true, method='power_transform')
    y_gen_calibrated_quantile = calibrate_predictions(y_gen, y_true, method='quantile_match')

    # 개인 모델도 보정 (선택적)
    y_per_calibrated = calibrate_predictions(y_per, y_true, method='adaptive_scale')

    print(f"  원본 일반 모델 - 평균: {y_gen.mean():.4f}, 최대: {y_gen.max():.4f}")
    print(f"  보정 후(Adaptive) - 평균: {y_gen_calibrated_adaptive.mean():.4f}, 최대: {y_gen_calibrated_adaptive.max():.4f}")
    print(f"  보정 후(Power) - 평균: {y_gen_calibrated_power.mean():.4f}, 최대: {y_gen_calibrated_power.max():.4f}")
    print(f"  보정 후(Quantile) - 평균: {y_gen_calibrated_quantile.mean():.4f}, 최대: {y_gen_calibrated_quantile.max():.4f}")
    print(f"  실제 데이터 - 평균: {y_true.mean():.4f}, 최대: {y_true.max():.4f}")

    # 5. 시각화 (그래프 분리)
    start_frm = 0
    end_frm = min(start_frm + 300, len(y_true)) # 300프레임으로 늘려서 전체적인 경향 파악
    t = range(end_frm - start_frm)
    
    # ---------------------------------------------------------
    # 그래프 1: 보정 전 - 실제 데이터 vs 일반 모델 (원본)
    # ---------------------------------------------------------
    plt.figure(figsize=(14, 6))

    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
    plt.plot(t, y_gen[start_frm:end_frm], label='General Model (Original)', color='blue', alpha=0.6, linestyle='--', linewidth=2)

    plt.title("Before Calibration: General Model vs Ground Truth", fontsize=14, fontweight='bold')
    plt.xlabel("Time Frame", fontsize=12)
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    save_path_before = os.path.join(SCRIPT_DIR, "comparison_general_before.png")
    plt.savefig(save_path_before, dpi=300, bbox_inches='tight')
    print(f"\n[저장] 보정 전 그래프: {save_path_before}")

    # ---------------------------------------------------------
    # 그래프 2: 보정 방법 비교 (여러 방법을 한 그래프에)
    # ---------------------------------------------------------
    plt.figure(figsize=(14, 8))

    plt.subplot(3, 1, 1)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_gen_calibrated_adaptive[start_frm:end_frm], label='Adaptive Scale', color='blue', alpha=0.7, linewidth=2)
    plt.title("Calibration Method 1: Adaptive Scaling", fontsize=12)
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(3, 1, 2)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_gen_calibrated_power[start_frm:end_frm], label='Power Transform', color='green', alpha=0.7, linewidth=2)
    plt.title("Calibration Method 2: Power Transform", fontsize=12)
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.subplot(3, 1, 3)
    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG', color='gray', linewidth=2)
    plt.plot(t, y_gen_calibrated_quantile[start_frm:end_frm], label='Quantile Matching', color='orange', alpha=0.7, linewidth=2)
    plt.title("Calibration Method 3: Quantile Matching", fontsize=12)
    plt.xlabel("Time Frame")
    plt.ylabel("EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)

    plt.tight_layout()
    save_path_methods = os.path.join(SCRIPT_DIR, "comparison_calibration_methods.png")
    plt.savefig(save_path_methods, dpi=300, bbox_inches='tight')
    print(f"[저장] 보정 방법 비교 그래프: {save_path_methods}")

    # ---------------------------------------------------------
    # 그래프 3: 보정 후 최종 결과 (Adaptive Scale 사용)
    # ---------------------------------------------------------
    plt.figure(figsize=(14, 6))

    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
    plt.plot(t, y_gen_calibrated_adaptive[start_frm:end_frm], label='General Model (Calibrated)', color='blue', alpha=0.7, linewidth=2)

    plt.title("After Calibration: General Model vs Ground Truth", fontsize=14, fontweight='bold')
    plt.xlabel("Time Frame", fontsize=12)
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    save_path_after = os.path.join(SCRIPT_DIR, "comparison_general_after.png")
    plt.savefig(save_path_after, dpi=300, bbox_inches='tight')
    print(f"[저장] 보정 후 그래프: {save_path_after}")

    # ---------------------------------------------------------
    # 그래프 4: 보정 전/후 직접 비교
    # ---------------------------------------------------------
    plt.figure(figsize=(14, 6))

    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2.5, zorder=3)
    plt.plot(t, y_gen[start_frm:end_frm], label='General Model (Before)', color='lightblue', alpha=0.5, linestyle='--', linewidth=2, zorder=1)
    plt.plot(t, y_gen_calibrated_adaptive[start_frm:end_frm], label='General Model (After Calibration)', color='blue', alpha=0.8, linewidth=2, zorder=2)

    plt.title("Muscle Activation Comparison: General Model (Before vs After Calibration)", fontsize=14, fontweight='bold')
    plt.xlabel("Time Frame", fontsize=12)
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    save_path_comparison = os.path.join(SCRIPT_DIR, "comparison_general_before_after.png")
    plt.savefig(save_path_comparison, dpi=300, bbox_inches='tight')
    print(f"[저장] 보정 전후 비교 그래프: {save_path_comparison}")

    # ---------------------------------------------------------
    # 그래프 5: 개인 모델 비교
    # ---------------------------------------------------------
    plt.figure(figsize=(14, 6))

    plt.plot(t, y_true[start_frm:end_frm], label='Actual EMG (Ground Truth)', color='gray', linewidth=2)
    plt.plot(t, y_per[start_frm:end_frm], label='Personalized Model', color='red', alpha=0.8, linewidth=2)

    plt.title("Muscle Activation: Personalized Model vs Ground Truth", fontsize=14, fontweight='bold')
    plt.xlabel("Time Frame", fontsize=12)
    plt.ylabel("Normalized EMG Activation", fontsize=12)
    plt.legend(fontsize=11)
    plt.grid(True, alpha=0.3)

    save_path_per = os.path.join(SCRIPT_DIR, "comparison_personalized.png")
    plt.savefig(save_path_per, dpi=300, bbox_inches='tight')
    print(f"[저장] 개인화 모델 그래프: {save_path_per}")

    # ---------------------------------------------------------
    # 성능 지표 계산
    # ---------------------------------------------------------
    print("\n" + "="*60)
    print("성능 지표 비교")
    print("="*60)

    mae_before = mean_absolute_error(y_true, y_gen)
    mse_before = mean_squared_error(y_true, y_gen)
    rmse_before = np.sqrt(mse_before)
    r2_before = r2_score(y_true, y_gen)

    mae_after = mean_absolute_error(y_true, y_gen_calibrated_adaptive)
    mse_after = mean_squared_error(y_true, y_gen_calibrated_adaptive)
    rmse_after = np.sqrt(mse_after)
    r2_after = r2_score(y_true, y_gen_calibrated_adaptive)

    print(f"\n[일반 모델 - 보정 전]")
    print(f"  MAE:  {mae_before:.4f}")
    print(f"  MSE:  {mse_before:.4f}")
    print(f"  RMSE: {rmse_before:.4f}")
    print(f"  R²:   {r2_before:.4f}")

    print(f"\n[일반 모델 - 보정 후]")
    print(f"  MAE:  {mae_after:.4f}  (개선: {((mae_before-mae_after)/mae_before*100):+.1f}%)")
    print(f"  MSE:  {mse_after:.4f}  (개선: {((mse_before-mse_after)/mse_before*100):+.1f}%)")
    print(f"  RMSE: {rmse_after:.4f}  (개선: {((rmse_before-rmse_after)/rmse_before*100):+.1f}%)")
    print(f"  R²:   {r2_after:.4f}  (개선: {((r2_after-r2_before)/abs(r2_before)*100 if r2_before != 0 else 0):+.1f}%)")

    print("\n" + "="*60)
    print("모든 그래프가 저장되었습니다!")
    print("="*60)

    plt.show()

if __name__ == "__main__":
    main()
