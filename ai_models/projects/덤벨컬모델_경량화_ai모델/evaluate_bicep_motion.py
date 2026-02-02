"""
덤벨컬 이두박근 EMG 모델 평가 (좌/우 분리)

출력 채널:
- output[0] = 왼쪽 이두박근 EMG
- output[1] = 오른쪽 이두박근 EMG

실행: python evaluate_bicep_motion.py
"""
import json
import numpy as np
import torch
import torch.nn as nn
from torch.utils.data import Dataset, DataLoader
from pathlib import Path
from scipy import stats

DATA_DIR = Path(__file__).parent
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
SEQ_LEN, BATCH_SIZE = 30, 32


class EMGDataset(Dataset):
    def __init__(self, X, y):
        self.X = torch.tensor(X, dtype=torch.float32)
        self.y = torch.tensor(y, dtype=torch.float32)

    def __len__(self):
        return len(self.X)

    def __getitem__(self, idx):
        return self.X[idx], self.y[idx]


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
    """좌우 완전 독립 출력 모델 (Decoupled Output)"""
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

        # 좌우 독립 출력 헤드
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

        self.peak_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 4), nn.GELU(),
            nn.Linear(hidden_dim // 4, 1)
        )

    def forward(self, x, return_peak=False):
        x = self.input_proj(x) + self.pos_embed
        x = self.encoder(x)
        x = self.self_attention(x)
        left_out = self.left_head(x)
        right_out = self.right_head(x)
        out = torch.cat([left_out, right_out], dim=-1)
        if return_peak:
            return out, self.peak_head(x)
        return out


def calc_metrics(y_true, y_pred, threshold=0.4):
    """단일 채널 메트릭 계산"""
    yt, yp = y_true.flatten(), y_pred.flatten()

    mse = np.mean((yt - yp) ** 2)
    rmse = np.sqrt(mse)
    mae = np.mean(np.abs(yt - yp))

    ss_res = np.sum((yt - yp) ** 2)
    ss_tot = np.sum((yt - yt.mean()) ** 2)
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0

    corr = stats.pearsonr(yt, yp)[0] if len(yt) > 1 else 0

    pm = yt > threshold
    if pm.sum() > 10:
        peak_mse = np.mean((yt[pm] - yp[pm]) ** 2)
        peak_mae = np.mean(np.abs(yt[pm] - yp[pm]))
        peak_corr = stats.pearsonr(yt[pm], yp[pm])[0] if pm.sum() > 1 else 0
    else:
        peak_mse = peak_mae = peak_corr = 0

    npm = ~pm
    if npm.sum() > 0:
        np_mse = np.mean((yt[npm] - yp[npm]) ** 2)
        np_mae = np.mean(np.abs(yt[npm] - yp[npm]))
    else:
        np_mse = np_mae = 0

    return {
        'MSE': mse, 'RMSE': rmse, 'MAE': mae, 'R2': r2, 'Pearson': corr,
        'Peak_MSE': peak_mse, 'Peak_MAE': peak_mae, 'Peak_Pearson': peak_corr,
        'Peak_Count': int(pm.sum()),
        'NonPeak_MSE': np_mse, 'NonPeak_MAE': np_mae
    }


def main():
    print("=" * 60)
    print("덤벨컬 EMG 모델 평가 (좌/우 분리)")
    print("=" * 60)

    ckpt_path = DATA_DIR / "best_bicep_motion.pth"
    if not ckpt_path.exists():
        ckpt_path = DATA_DIR / "final_bicep_motion.pth"
    if not ckpt_path.exists():
        print("모델 없음")
        return

    ckpt = torch.load(ckpt_path, map_location=DEVICE, weights_only=False)
    uses_logits = ckpt.get('uses_logits', False)
    output_dim = ckpt.get('output_dim', 1)
    print(f"모델: {ckpt_path.name}, 입력: {ckpt['input_dim']}, 출력: {output_dim}, Logits: {uses_logits}")

    model = BicepEMGModel(
        ckpt['input_dim'], ckpt['output_dim'], ckpt['hidden_dim'],
        ckpt['num_heads'], ckpt['num_layers'], seq_len=SEQ_LEN
    ).to(DEVICE)
    model.load_state_dict(ckpt['model_state_dict'])
    model.eval()

    X_val = np.load(DATA_DIR / "X_val_motion.npy")
    y_val = np.load(DATA_DIR / "y_val_motion.npy")
    print(f"검증: X={X_val.shape}, y={y_val.shape}")

    loader = DataLoader(EMGDataset(X_val, y_val), batch_size=BATCH_SIZE, shuffle=False)

    preds, targets = [], []
    with torch.no_grad():
        for X, y in loader:
            out = model(X.to(DEVICE))
            if uses_logits:
                out = torch.sigmoid(out)
            preds.append(out.cpu().numpy())
            targets.append(y.numpy())

    y_pred = np.concatenate(preds)
    y_true = np.concatenate(targets)

    print("\n" + "=" * 50)
    print("평가 결과")
    print("=" * 50)

    if output_dim == 2:
        # 좌/우 분리 평가
        print("\n[왼쪽 이두박근 (Left Bicep)]")
        m_left = calc_metrics(y_true[:, :, 0], y_pred[:, :, 0])
        for k in ['MSE', 'RMSE', 'MAE', 'R2', 'Pearson']:
            print(f"  {k:>10}: {m_left[k]:.6f}")
        print(f"  [피크] Peak_Pearson: {m_left['Peak_Pearson']:.6f} (n={m_left['Peak_Count']})")

        print("\n[오른쪽 이두박근 (Right Bicep)]")
        m_right = calc_metrics(y_true[:, :, 1], y_pred[:, :, 1])
        for k in ['MSE', 'RMSE', 'MAE', 'R2', 'Pearson']:
            print(f"  {k:>10}: {m_right[k]:.6f}")
        print(f"  [피크] Peak_Pearson: {m_right['Peak_Pearson']:.6f} (n={m_right['Peak_Count']})")

        # 전체 평균
        print("\n[전체 평균]")
        avg_r2 = (m_left['R2'] + m_right['R2']) / 2
        avg_pearson = (m_left['Pearson'] + m_right['Pearson']) / 2
        avg_peak_pearson = (m_left['Peak_Pearson'] + m_right['Peak_Pearson']) / 2
        print(f"  {'R2':>10}: {avg_r2:.6f}")
        print(f"  {'Pearson':>10}: {avg_pearson:.6f}")
        print(f"  {'Peak_Pearson':>10}: {avg_peak_pearson:.6f}")

        results = {
            'left': m_left,
            'right': m_right,
            'average': {
                'R2': avg_r2,
                'Pearson': avg_pearson,
                'Peak_Pearson': avg_peak_pearson
            }
        }
    else:
        # 단일 출력 (구버전 호환)
        m = calc_metrics(y_true, y_pred)
        print("\n[전체]")
        for k in ['MSE', 'RMSE', 'MAE', 'R2', 'Pearson']:
            print(f"  {k:>10}: {m[k]:.6f}")
        print(f"\n[피크] (n={m['Peak_Count']})")
        for k in ['Peak_MSE', 'Peak_MAE', 'Peak_Pearson']:
            print(f"  {k:>15}: {m[k]:.6f}")
        results = m

    # JSON으로 변환 가능하도록 처리
    def convert_to_serializable(obj):
        if isinstance(obj, dict):
            return {k: convert_to_serializable(v) for k, v in obj.items()}
        elif isinstance(obj, (np.floating, float)):
            return float(obj)
        elif isinstance(obj, (np.integer, int)):
            return int(obj)
        else:
            return obj

    with open(DATA_DIR / "eval_results_motion.json", "w") as f:
        json.dump(convert_to_serializable(results), f, indent=2)

    print("\n완료!")


if __name__ == "__main__":
    main()
