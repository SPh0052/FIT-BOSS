"""
일반 모델 vs 개인 모델 vs 실제 EMG 비교 그래프

실행: python plot_comparison.py
(mia2 가상환경에서 실행)
"""
import os
import numpy as np
import torch
import matplotlib.pyplot as plt
import matplotlib
matplotlib.rcParams['font.family'] = 'Malgun Gothic'
matplotlib.rcParams['axes.unicode_minus'] = False

from adapter_model import BicepEMGModel, PersonalizedBicepModel

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
USER_ID = 1


def load_models():
    """베이스 모델 + 개인화 모델 로드"""
    # 베이스 모델
    base_path = os.path.join(DATA_DIR, 'best_bicep_3d.pth')
    ckpt = torch.load(base_path, map_location=DEVICE, weights_only=False)

    base_model = BicepEMGModel(
        input_dim=ckpt['input_dim'],
        output_dim=ckpt['output_dim'],
        hidden_dim=ckpt['hidden_dim'],
        num_heads=ckpt['num_heads'],
        num_layers=ckpt['num_layers'],
        seq_len=ckpt.get('seq_len', 30)
    ).to(DEVICE)
    base_model.load_state_dict(ckpt['model_state_dict'])
    base_model.eval()

    # 개인화 모델
    personal_model = PersonalizedBicepModel(user_id=USER_ID)
    personal_model.eval_mode()

    return base_model, personal_model


def predict(base_model, personal_model, X):
    """두 모델로 추론"""
    X_tensor = torch.tensor(X, dtype=torch.float32).to(DEVICE)

    with torch.no_grad():
        # 베이스 모델
        base_pred = torch.clamp(base_model(X_tensor), 0, 1)

        # 개인화 모델 (곱셈 방식 - realtime과 동일)
        base_out = personal_model.base_model(X_tensor)
        adapter_delta = personal_model.adapter.adapter(base_out)
        scale = 1.0 + 0.5 * torch.tanh(adapter_delta)
        personal_pred = torch.clamp(base_out * scale, 0, 1)

    return base_pred.cpu().numpy(), personal_pred.cpu().numpy()


def plot_comparison(actual, base_pred, personal_pred, side='R', save_path=None):
    """비교 그래프 그리기"""
    n_samples = len(actual)
    time_axis = np.arange(n_samples) / 30.0  # 30fps 기준 초 단위

    fig, axes = plt.subplots(2, 1, figsize=(14, 8), gridspec_kw={'height_ratios': [3, 1]})

    # === 메인 그래프 ===
    ax = axes[0]
    ax.plot(time_axis, actual * 100, color='#2196F3', linewidth=2.0, label='실제 EMG', alpha=0.9)
    ax.plot(time_axis, base_pred * 100, color='#F44336', linewidth=1.5, label='일반 모델', alpha=0.7, linestyle='--')
    ax.plot(time_axis, personal_pred * 100, color='#4CAF50', linewidth=1.5, label='개인 모델', alpha=0.8)

    ax.set_ylabel('근활성도 (%)', fontsize=13)
    ax.set_title(f'EMG 추론 비교 — {side}팔 (일반 모델 vs 개인 모델 vs 실제 EMG)', fontsize=15, fontweight='bold')
    ax.legend(fontsize=12, loc='upper right')
    ax.set_ylim(-5, 105)
    ax.grid(True, alpha=0.3)
    ax.set_xlim(0, time_axis[-1])

    # MSE 표시
    base_mse = np.mean((actual - base_pred) ** 2)
    personal_mse = np.mean((actual - personal_pred) ** 2)
    improvement = (base_mse - personal_mse) / base_mse * 100 if base_mse > 0 else 0

    stats_text = (
        f'일반 모델 MSE: {base_mse:.4f}\n'
        f'개인 모델 MSE: {personal_mse:.4f}\n'
        f'개선율: {improvement:.1f}%'
    )
    ax.text(0.02, 0.95, stats_text, transform=ax.transAxes, fontsize=11,
            verticalalignment='top', bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.8))

    # === 오차 그래프 ===
    ax2 = axes[1]
    base_error = np.abs(actual - base_pred) * 100
    personal_error = np.abs(actual - personal_pred) * 100

    ax2.fill_between(time_axis, base_error, color='#F44336', alpha=0.3, label='일반 모델 오차')
    ax2.fill_between(time_axis, personal_error, color='#4CAF50', alpha=0.3, label='개인 모델 오차')
    ax2.plot(time_axis, base_error, color='#F44336', linewidth=0.8, alpha=0.5)
    ax2.plot(time_axis, personal_error, color='#4CAF50', linewidth=0.8, alpha=0.5)

    ax2.set_xlabel('시간 (초)', fontsize=13)
    ax2.set_ylabel('오차 (%p)', fontsize=13)
    ax2.legend(fontsize=10, loc='upper right')
    ax2.grid(True, alpha=0.3)
    ax2.set_xlim(0, time_axis[-1])

    plt.tight_layout()

    if save_path:
        plt.savefig(save_path, dpi=150, bbox_inches='tight')
        print(f"[저장] {save_path}")

    plt.show()


def main():
    print("=" * 60)
    print("일반 모델 vs 개인 모델 비교 그래프 생성")
    print("=" * 60)

    # 모델 로드
    base_model, personal_model = load_models()

    # 캘리브레이션 데이터 로드 (최신)
    import glob
    cal_dir = os.path.join(DATA_DIR, 'calibration_data', f'user_{USER_ID}')
    x_files = sorted(glob.glob(os.path.join(cal_dir, 'X_calibration_*.npy')))
    y_files = sorted(glob.glob(os.path.join(cal_dir, 'y_calibration_*.npy')))

    if not x_files:
        print("[ERROR] 캘리브레이션 데이터 없음!")
        return

    X = np.load(x_files[-1])
    y = np.load(y_files[-1])
    print(f"데이터: X={X.shape}, y={y.shape}")

    # 추론
    base_pred, personal_pred = predict(base_model, personal_model, X)

    # 마지막 프레임 추출 (시계열)
    actual_last = y[:, -1, :]        # (N, 2) → [L, R]
    base_last = base_pred[:, -1, :]
    personal_last = personal_pred[:, -1, :]

    # R팔 그래프 (캘리브레이션 데이터에 R 데이터 있음)
    r_actual = actual_last[:, 1]
    r_base = base_last[:, 1]
    r_personal = personal_last[:, 1]

    # R값이 있는지 확인
    if np.max(r_actual) > 0.01:
        plot_comparison(r_actual, r_base, r_personal, side='R(오른)',
                        save_path=os.path.join(DATA_DIR, 'comparison_R.png'))
    else:
        print("[INFO] R EMG 데이터가 0입니다.")

    # L팔 그래프
    l_actual = actual_last[:, 0]
    l_base = base_last[:, 0]
    l_personal = personal_last[:, 0]

    if np.max(l_actual) > 0.01:
        plot_comparison(l_actual, l_base, l_personal, side='L(왼)',
                        save_path=os.path.join(DATA_DIR, 'comparison_L.png'))
    else:
        print("[INFO] L EMG 데이터가 0입니다 (캘리브레이션 시 왼팔 미측정)")

    # === 전체 프레임 연속 시각화 (더 자연스러운 시계열) ===
    # 각 시퀀스의 마지막 프레임만 이어붙이면 불연속적이므로
    # 연속 구간을 선택해서 보여주기
    n_show = min(200, len(X))  # 최대 200 샘플 (~6.7초)
    print(f"\n연속 {n_show}샘플 구간 시각화 ({n_show/30:.1f}초)")

    if np.max(r_actual[:n_show]) > 0.01:
        plot_comparison(
            r_actual[:n_show], r_base[:n_show], r_personal[:n_show],
            side='R(오른) - 연속 구간',
            save_path=os.path.join(DATA_DIR, 'comparison_R_continuous.png')
        )


if __name__ == '__main__':
    main()
