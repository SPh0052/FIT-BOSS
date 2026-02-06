"""
개인화 모델 vs 일반 모델 비교 평가 스크립트

녹화된 CSV 데이터를 사용하여:
1. 실제 EMG (Ground Truth)
2. 개인화 모델 예측
3. 일반 모델 예측

을 비교하고 시각화합니다.

사용법:
    python compare_models_evaluation.py [CSV파일경로]
"""

import os
import sys
import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib import font_manager, rc
import torch
import torch.nn as nn
from scipy import stats
from sklearn.metrics import mean_squared_error, mean_absolute_error, r2_score

# 한글 폰트 설정
try:
    font_path = "C:/Windows/Fonts/malgun.ttf"
    font_name = font_manager.FontProperties(fname=font_path).get_name()
    rc('font', family=font_name)
except:
    pass
plt.rcParams['axes.unicode_minus'] = False

# 경로 설정
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, SCRIPT_DIR)

# 모델 클래스 정의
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
    def __init__(self, input_dim=60, output_dim=2, hidden_dim=64, num_heads=4, num_layers=2, dropout=0.2, seq_len=30):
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
        x = self.input_proj(x) + self.pos_embed[:, :x.size(1), :]
        x = self.encoder(x)
        x = self.self_attention(x)
        left_out = self.left_head(x)
        right_out = self.right_head(x)
        return torch.cat([left_out, right_out], dim=-1)


# MediaPipe 인덱스
MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
MP_L_ELBOW, MP_R_ELBOW = 13, 14
MP_L_WRIST, MP_R_WRIST = 15, 16
MP_L_HIP, MP_R_HIP = 23, 24

DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
SEQ_LEN = 30


def compute_angle(p1, p2, p3):
    v1, v2 = p1 - p2, p3 - p2
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-8 or n2 < 1e-8:
        return 1.0
    return np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0)


def compute_unit_vector(p1, p2):
    v = p2 - p1
    n = np.linalg.norm(v)
    return v / n if n > 1e-8 else np.zeros(3)


def compute_distance(p1, p2):
    return np.linalg.norm(p2 - p1)


def extract_features(joints, prev=None, prev2=None, ref_pos=None):
    """피처 추출 (realtime_bicep_integrated.py와 동일)"""
    ls, rs = joints['L_Shoulder'], joints['R_Shoulder']
    le, re = joints['L_Elbow'], joints['R_Elbow']
    lw, rw = joints['L_Wrist'], joints['R_Wrist']
    lh, rh = joints.get('L_Hip', np.zeros(3)), joints.get('R_Hip', np.zeros(3))

    chest_center = (ls + rs) / 2
    ls_rel = ls - chest_center
    rs_rel = rs - chest_center
    lw_rel = lw - chest_center
    rw_rel = rw - chest_center

    features = []

    # 1. 관절 각도 (코사인)
    l_ea = compute_angle(ls, le, lw)
    r_ea = compute_angle(rs, re, rw)
    features.extend([l_ea, r_ea])
    sc = chest_center
    features.extend([compute_angle(sc, ls, le), compute_angle(sc, rs, re)])

    # 2. 뼈 단위벡터
    for p1, p2 in [(ls, le), (rs, re), (le, lw), (re, rw), (ls, rs)]:
        features.extend(compute_unit_vector(p1, p2).tolist())

    # 3. 보조
    sw = np.linalg.norm(rs - ls)
    features.extend([sw, lw_rel[1] - rw_rel[1], (le - chest_center)[1] - (re - chest_center)[1]])

    # 4. Bicep 특화
    l_curl = (1.0 - l_ea) / 2.0
    r_curl = (1.0 - r_ea) / 2.0
    features.extend([l_curl, r_curl])

    l_wh = ls_rel[1] - lw_rel[1]
    r_wh = rs_rel[1] - rw_rel[1]
    features.extend([l_wh, r_wh])

    vert = np.array([0, 1, 0])
    features.extend([np.dot(compute_unit_vector(le, lw), vert), np.dot(compute_unit_vector(re, rw), vert)])

    features.extend((lw_rel - ls_rel).tolist())
    features.extend((rw_rel - rs_rel).tolist())
    features.append((l_curl + r_curl) / 2.0)
    features.extend([l_curl - r_curl, l_wh - r_wh])

    # 5. 거리 기반
    l_dist, r_dist = compute_distance(ls, lw), compute_distance(rs, rw)
    features.extend([l_dist / sw if sw > 0.01 else l_dist, r_dist / sw if sw > 0.01 else r_dist])

    if prev:
        pl_dist = compute_distance(prev['L_Shoulder'], prev['L_Wrist'])
        pr_dist = compute_distance(prev['R_Shoulder'], prev['R_Wrist'])
        l_dv, r_dv = l_dist - pl_dist, r_dist - pr_dist
    else:
        l_dv = r_dv = pl_dist = pr_dist = 0
    features.extend([l_dv, r_dv])

    if prev and prev2:
        ppl = compute_distance(prev2['L_Shoulder'], prev2['L_Wrist'])
        ppr = compute_distance(prev2['R_Shoulder'], prev2['R_Wrist'])
        features.extend([l_dv - (pl_dist - ppl), r_dv - (pr_dist - ppr)])
    else:
        features.extend([0.0, 0.0])

    # 6. 안정성
    if ref_pos is not None:
        features.extend([np.linalg.norm(ls - ref_pos[0]), np.linalg.norm(rs - ref_pos[1])])
    else:
        features.extend([0.0, 0.0])

    hc = (lh + rh) / 2
    features.extend([np.linalg.norm(sc[:2] - hc[:2]), abs(lh[2] - rh[2])])

    return np.array(features, dtype=np.float32)


def extract_angles(joints):
    ls, rs = joints['L_Shoulder'], joints['R_Shoulder']
    le, re = joints['L_Elbow'], joints['R_Elbow']
    lw, rw = joints['L_Wrist'], joints['R_Wrist']
    sc = (ls + rs) / 2
    return np.array([
        compute_angle(ls, le, lw), compute_angle(rs, re, rw),
        compute_angle(sc, ls, le), compute_angle(sc, rs, re)
    ], dtype=np.float32)


def load_csv_data(csv_path):
    """CSV 파일에서 관절 데이터와 EMG 로드"""
    df = pd.read_csv(csv_path)

    # EMG 데이터
    emg_raw = df['emg_1'].values.astype(np.float32)

    # 관절 데이터 (33개 * 3좌표)
    joint_cols = []
    for i in range(33):
        joint_cols.extend([f'joint_{i}_x', f'joint_{i}_y', f'joint_{i}_z'])

    joints_flat = df[joint_cols].values.astype(np.float32)
    joints_data = joints_flat.reshape(-1, 33, 3)

    return joints_data, emg_raw


def normalize_emg(emg):
    """EMG 정규화 (0~1)"""
    non_zero = emg[emg > 0.01]
    if len(non_zero) == 0:
        return np.zeros_like(emg)
    max_val = np.percentile(non_zero, 95)
    if max_val < 1e-8:
        return np.zeros_like(emg)
    return np.clip(emg / max_val, 0, 1)


def build_joints_dict(landmarks, indices):
    """landmarks 배열에서 joints 딕셔너리 생성"""
    return {
        'L_Shoulder': np.array(landmarks[indices['L_Shoulder']]),
        'R_Shoulder': np.array(landmarks[indices['R_Shoulder']]),
        'L_Elbow': np.array(landmarks[indices['L_Elbow']]),
        'R_Elbow': np.array(landmarks[indices['R_Elbow']]),
        'L_Wrist': np.array(landmarks[indices['L_Wrist']]),
        'R_Wrist': np.array(landmarks[indices['R_Wrist']]),
        'L_Hip': np.array(landmarks[indices['L_Hip']]),
        'R_Hip': np.array(landmarks[indices['R_Hip']]),
    }


def run_inference(model, features_seq, uses_logits=True):
    """모델 추론"""
    X = torch.tensor(features_seq, dtype=torch.float32).unsqueeze(0).to(DEVICE)
    with torch.no_grad():
        pred = model(X)
        if uses_logits:
            pred = torch.sigmoid(pred)
        # 오른팔(R) 예측값 반환 (인덱스 1)
        return float(torch.clamp(pred[0, -1, 1], 0, 1).item())


def evaluate_model(ground_truth, predictions, model_name):
    """모델 평가 지표 계산"""
    # NaN 제거
    mask = ~(np.isnan(ground_truth) | np.isnan(predictions))
    gt = ground_truth[mask]
    pred = predictions[mask]

    if len(gt) < 10:
        print(f"[경고] {model_name}: 유효한 샘플 수가 너무 적습니다 (n={len(gt)}). NaN이 포함되어 있을 수 있습니다.")
        return {
            'name': model_name,
            'MSE': np.nan,
            'RMSE': np.nan,
            'MAE': np.nan,
            'R²': np.nan,
            'Pearson r': np.nan,
            'Pearson p': np.nan,
            'Spearman ρ': np.nan,
            'Spearman p': np.nan,
        }

    mse = mean_squared_error(gt, pred)
    rmse = np.sqrt(mse)
    mae = mean_absolute_error(gt, pred)

    # R² (결정계수)
    r2 = r2_score(gt, pred)

    # 피어슨 상관계수
    corr, p_value = stats.pearsonr(gt, pred)

    # 스피어만 상관계수 (순위 기반)
    spearman_corr, spearman_p = stats.spearmanr(gt, pred)

    return {
        'name': model_name,
        'MSE': mse,
        'RMSE': rmse,
        'MAE': mae,
        'R²': r2,
        'Pearson r': corr,
        'Pearson p': p_value,
        'Spearman ρ': spearman_corr,
        'Spearman p': spearman_p,
    }


def main():
    print("=" * 70)
    print("  개인화 모델 vs 일반 모델 비교 평가")
    print("=" * 70)

    # CSV 파일 경로
    if len(sys.argv) > 1:
        csv_path = sys.argv[1]
    else:
        # 기본 경로
        data_dir = os.path.join(SCRIPT_DIR, "personal_data")
        csv_files = [f for f in os.listdir(data_dir) if f.endswith('.csv')] if os.path.exists(data_dir) else []

        if not csv_files:
            # recordings 폴더 확인
            rec_dir = os.path.join(SCRIPT_DIR, "..", "camera", "recordings")
            if os.path.exists(rec_dir):
                csv_files = [os.path.join(rec_dir, f) for f in os.listdir(rec_dir) if f.endswith('.csv')]
                if csv_files:
                    csv_path = max(csv_files, key=os.path.getmtime)  # 가장 최근 파일
                else:
                    print("[오류] CSV 파일을 찾을 수 없습니다.")
                    print("사용법: python compare_models_evaluation.py [CSV파일경로]")
                    return
            else:
                print("[오류] CSV 파일을 찾을 수 없습니다.")
                return
        else:
            csv_path = os.path.join(data_dir, csv_files[0])

    print(f"\n[데이터] {csv_path}")

    # 데이터 로드
    joints_data, emg_raw = load_csv_data(csv_path)
    emg_norm = normalize_emg(emg_raw)

    print(f"  - 프레임 수: {len(joints_data)}")
    print(f"  - EMG 범위: {emg_raw.min():.1f} ~ {emg_raw.max():.1f}")

    # 모델 로드
    personal_model_path = os.path.join(SCRIPT_DIR, 'my_bicep_model.pth')
    general_model_path = os.path.join(SCRIPT_DIR, 'best_bicep_motion.pth')

    if not os.path.exists(general_model_path):
        general_model_path = os.path.join(SCRIPT_DIR, 'final_bicep_motion.pth')

    models = {}

    # 개인화 모델 로드
    if os.path.exists(personal_model_path):
        ckpt = torch.load(personal_model_path, map_location=DEVICE, weights_only=False)
        model = BicepEMGModel(
            input_dim=ckpt.get('input_dim', 63),
            hidden_dim=ckpt.get('hidden_dim', 64),
            num_heads=ckpt.get('num_heads', 4),
            num_layers=ckpt.get('num_layers', 2),
            seq_len=SEQ_LEN
        ).to(DEVICE)
        model.load_state_dict(ckpt['model_state_dict'], strict=False)
        model.eval()
        models['personal'] = {
            'model': model,
            'uses_logits': ckpt.get('uses_logits', True),
            'use_normalized': True,  # 개인화 모델은 정규화 좌표 사용
            'name': '개인화 모델'
        }
        print(f"\n[모델] 개인화 모델 로드 완료: {personal_model_path}")
    else:
        print(f"\n[경고] 개인화 모델 없음: {personal_model_path}")

    # 일반 모델 로드
    if os.path.exists(general_model_path):
        ckpt = torch.load(general_model_path, map_location=DEVICE, weights_only=False)
        model = BicepEMGModel(
            input_dim=ckpt.get('input_dim', 63),
            hidden_dim=ckpt.get('hidden_dim', 64),
            num_heads=ckpt.get('num_heads', 4),
            num_layers=ckpt.get('num_layers', 2),
            seq_len=SEQ_LEN
        ).to(DEVICE)
        model.load_state_dict(ckpt['model_state_dict'], strict=False)
        model.eval()
        models['general'] = {
            'model': model,
            'uses_logits': ckpt.get('uses_logits', True),
            'use_normalized': False,  # 일반 모델은 월드 좌표 사용 (but CSV는 정규화 좌표만 있음)
            'name': '일반 모델'
        }
        print(f"[모델] 일반 모델 로드 완료: {general_model_path}")
    else:
        print(f"[경고] 일반 모델 없음: {general_model_path}")

    if len(models) < 2:
        print("\n[오류] 비교할 모델이 2개 이상 필요합니다.")
        return

    # 인덱스 매핑
    indices = {
        'L_Shoulder': MP_L_SHOULDER, 'R_Shoulder': MP_R_SHOULDER,
        'L_Elbow': MP_L_ELBOW, 'R_Elbow': MP_R_ELBOW,
        'L_Wrist': MP_L_WRIST, 'R_Wrist': MP_R_WRIST,
        'L_Hip': MP_L_HIP, 'R_Hip': MP_R_HIP,
    }

    # 피처 추출 및 추론
    print("\n[처리] 피처 추출 및 추론 중...")

    predictions = {key: [] for key in models.keys()}
    ground_truth = []

    feature_buffer = []
    joints_history = []
    angles_history = []
    ref_pos = None

    for i in range(len(joints_data)):
        landmarks = joints_data[i]
        joints = build_joints_dict(landmarks, indices)

        # ref_pos 초기화 (처음 10프레임)
        if i < 10:
            if ref_pos is None:
                ref_pos = [joints['L_Shoulder'].copy(), joints['R_Shoulder'].copy()]
            else:
                ref_pos[0] = (ref_pos[0] * i + joints['L_Shoulder']) / (i + 1)
                ref_pos[1] = (ref_pos[1] * i + joints['R_Shoulder']) / (i + 1)
            ref_pos_arr = np.array(ref_pos)
        else:
            ref_pos_arr = np.array(ref_pos)

        # 피처 추출
        prev = joints_history[-1] if len(joints_history) >= 1 else None
        prev2 = joints_history[-2] if len(joints_history) >= 2 else None

        base = extract_features(joints, prev, prev2, ref_pos_arr)
        angles = extract_angles(joints)

        vel = angles - angles_history[-1] if len(angles_history) >= 1 else np.zeros(4, dtype=np.float32)
        acc = vel - (angles_history[-1] - angles_history[-2]) if len(angles_history) >= 2 else np.zeros(4, dtype=np.float32)
        motion_mag = np.array([np.abs(vel).sum()], dtype=np.float32)
        extra = np.array([abs(vel[0]) + abs(vel[1]),
                          base[40] + base[41] if len(base) > 41 else 0,
                          motion_mag[0] / 4.0], dtype=np.float32)

        full = np.concatenate([base, vel, acc, motion_mag, vel[:2], acc[:2], extra])
        feature_buffer.append(full)

        joints_history.append(joints.copy())
        angles_history.append(angles)

        # 시퀀스가 충분하면 추론
        if len(feature_buffer) >= SEQ_LEN:
            seq = np.array(feature_buffer[-SEQ_LEN:])

            for key, model_info in models.items():
                pred = run_inference(model_info['model'], seq, model_info['uses_logits'])
                predictions[key].append(pred)

            ground_truth.append(emg_norm[i])

    # 배열 변환
    ground_truth = np.array(ground_truth)
    for key in predictions:
        predictions[key] = np.array(predictions[key])

    print(f"  - 유효 샘플 수: {len(ground_truth)}")

    # 평가
    print("\n" + "=" * 70)
    print("  평가 결과")
    print("=" * 70)

    results = []
    for key, model_info in models.items():
        result = evaluate_model(ground_truth, predictions[key], model_info['name'])
        results.append(result)

        print(f"\n[{result['name']}]")
        print(f"  MSE:  {result['MSE']:.6f}")
        print(f"  RMSE: {result['RMSE']:.6f}")
        print(f"  MAE:  {result['MAE']:.6f}")
        print(f"  R²:   {result['R²']:.4f}")
        print(f"  Pearson r:  {result['Pearson r']:.4f} (p={result['Pearson p']:.2e})")
        print(f"  Spearman ρ: {result['Spearman ρ']:.4f} (p={result['Spearman p']:.2e})")

    # 개선율 계산
    if len(results) >= 2:
        personal = results[0]
        general = results[1]

        print("\n" + "-" * 70)
        print("  개인화 모델 개선율 (일반 모델 대비)")
        print("-" * 70)

        mse_improve = (general['MSE'] - personal['MSE']) / general['MSE'] * 100
        rmse_improve = (general['RMSE'] - personal['RMSE']) / general['RMSE'] * 100
        mae_improve = (general['MAE'] - personal['MAE']) / general['MAE'] * 100
        r2_improve = (personal['R²'] - general['R²']) / abs(general['R²']) * 100 if general['R²'] != 0 else 0
        corr_improve = (personal['Pearson r'] - general['Pearson r']) / abs(general['Pearson r']) * 100 if general['Pearson r'] != 0 else 0

        print(f"  MSE 감소:      {mse_improve:+.1f}%")
        print(f"  RMSE 감소:     {rmse_improve:+.1f}%")
        print(f"  MAE 감소:      {mae_improve:+.1f}%")
        print(f"  R² 향상:       {r2_improve:+.1f}%")
        print(f"  상관계수 향상: {corr_improve:+.1f}%")

    # 시각화
    print("\n[시각화] 그래프 생성 중...")

    fig, axes = plt.subplots(3, 2, figsize=(14, 12))
    fig.suptitle('개인화 모델 vs 일반 모델 비교 평가', fontsize=16, fontweight='bold')

    time_axis = np.arange(len(ground_truth)) / 30.0  # 30 FPS 가정

    # 1. 시계열 비교 그래프
    ax1 = axes[0, 0]
    ax1.plot(time_axis, ground_truth, 'k-', label='실제 EMG', alpha=0.7, linewidth=1.5)
    ax1.plot(time_axis, predictions['personal'], 'b-', label='개인화 모델', alpha=0.8, linewidth=1.2)
    ax1.plot(time_axis, predictions['general'], 'r--', label='일반 모델', alpha=0.6, linewidth=1.2)
    ax1.set_xlabel('시간 (초)')
    ax1.set_ylabel('근육 활성도')
    ax1.set_title('시계열 비교')
    ax1.legend(loc='upper right')
    ax1.set_ylim(-0.05, 1.05)
    ax1.grid(True, alpha=0.3)

    # 2. 오차 비교
    ax2 = axes[0, 1]
    error_personal = np.abs(ground_truth - predictions['personal'])
    error_general = np.abs(ground_truth - predictions['general'])
    ax2.plot(time_axis, error_general, 'r-', label='일반 모델 오차', alpha=0.6)
    ax2.plot(time_axis, error_personal, 'b-', label='개인화 모델 오차', alpha=0.8)
    ax2.fill_between(time_axis, 0, error_general, alpha=0.2, color='red')
    ax2.fill_between(time_axis, 0, error_personal, alpha=0.2, color='blue')
    ax2.set_xlabel('시간 (초)')
    ax2.set_ylabel('절대 오차')
    ax2.set_title('오차 비교 (낮을수록 좋음)')
    ax2.legend(loc='upper right')
    ax2.grid(True, alpha=0.3)

    # 3. 산점도 - 개인화 모델
    ax3 = axes[1, 0]
    ax3.scatter(ground_truth, predictions['personal'], alpha=0.3, s=10, c='blue')
    ax3.plot([0, 1], [0, 1], 'k--', label='이상적 (y=x)')
    z = np.polyfit(ground_truth, predictions['personal'], 1)
    p = np.poly1d(z)
    ax3.plot([0, 1], [p(0), p(1)], 'b-', label=f'회귀선 (r={results[0]["Pearson r"]:.3f})')
    ax3.set_xlabel('실제 EMG')
    ax3.set_ylabel('예측 EMG')
    ax3.set_title('개인화 모델 - 실제 vs 예측')
    ax3.legend()
    ax3.set_xlim(-0.05, 1.05)
    ax3.set_ylim(-0.05, 1.05)
    ax3.grid(True, alpha=0.3)
    ax3.set_aspect('equal')

    # 4. 산점도 - 일반 모델
    ax4 = axes[1, 1]
    ax4.scatter(ground_truth, predictions['general'], alpha=0.3, s=10, c='red')
    ax4.plot([0, 1], [0, 1], 'k--', label='이상적 (y=x)')
    z = np.polyfit(ground_truth, predictions['general'], 1)
    p = np.poly1d(z)
    ax4.plot([0, 1], [p(0), p(1)], 'r-', label=f'회귀선 (r={results[1]["Pearson r"]:.3f})')
    ax4.set_xlabel('실제 EMG')
    ax4.set_ylabel('예측 EMG')
    ax4.set_title('일반 모델 - 실제 vs 예측')
    ax4.legend()
    ax4.set_xlim(-0.05, 1.05)
    ax4.set_ylim(-0.05, 1.05)
    ax4.grid(True, alpha=0.3)
    ax4.set_aspect('equal')

    # 5. 지표 비교 막대 그래프
    ax5 = axes[2, 0]
    metrics = ['RMSE', 'MAE']
    x = np.arange(len(metrics))
    width = 0.35
    personal_vals = [results[0]['RMSE'], results[0]['MAE']]
    general_vals = [results[1]['RMSE'], results[1]['MAE']]

    bars1 = ax5.bar(x - width/2, personal_vals, width, label='개인화 모델', color='blue', alpha=0.7)
    bars2 = ax5.bar(x + width/2, general_vals, width, label='일반 모델', color='red', alpha=0.7)

    ax5.set_ylabel('값 (낮을수록 좋음)')
    ax5.set_title('오차 지표 비교')
    ax5.set_xticks(x)
    ax5.set_xticklabels(metrics)
    ax5.legend()
    ax5.grid(True, alpha=0.3, axis='y')

    # 값 표시
    for bar in bars1:
        ax5.annotate(f'{bar.get_height():.4f}',
                     xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                     ha='center', va='bottom', fontsize=9)
    for bar in bars2:
        ax5.annotate(f'{bar.get_height():.4f}',
                     xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                     ha='center', va='bottom', fontsize=9)

    # 6. 상관계수 비교
    ax6 = axes[2, 1]
    metrics = ['Pearson r', 'R²']
    personal_vals = [results[0]['Pearson r'], results[0]['R²']]
    general_vals = [results[1]['Pearson r'], results[1]['R²']]

    bars1 = ax6.bar(x - width/2, personal_vals, width, label='개인화 모델', color='blue', alpha=0.7)
    bars2 = ax6.bar(x + width/2, general_vals, width, label='일반 모델', color='red', alpha=0.7)

    ax6.set_ylabel('값 (높을수록 좋음)')
    ax6.set_title('상관 지표 비교')
    ax6.set_xticks(x)
    ax6.set_xticklabels(metrics)
    ax6.legend()
    ax6.grid(True, alpha=0.3, axis='y')
    ax6.set_ylim(0, 1.1)

    for bar in bars1:
        ax6.annotate(f'{bar.get_height():.4f}',
                     xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                     ha='center', va='bottom', fontsize=9)
    for bar in bars2:
        ax6.annotate(f'{bar.get_height():.4f}',
                     xy=(bar.get_x() + bar.get_width()/2, bar.get_height()),
                     ha='center', va='bottom', fontsize=9)

    plt.tight_layout()

    # 저장
    output_path = os.path.join(SCRIPT_DIR, 'model_comparison_result.png')
    plt.savefig(output_path, dpi=150, bbox_inches='tight')
    print(f"\n[저장] 그래프 저장: {output_path}")

    plt.show()

    print("\n" + "=" * 70)
    print("  평가 완료!")
    print("=" * 70)


if __name__ == "__main__":
    main()
