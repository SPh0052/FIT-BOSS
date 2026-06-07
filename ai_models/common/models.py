"""
공용 EMG 예측 모델 정의

기존에는 동일한 BicepEMGModel / LowerBodyEMGModel 정의가 18개 파일에 복붙되어 있었다.
한 곳에서 정의하고 import해 쓰도록 통합한다.

체크포인트(.pth) 호환:
- 아키텍처(레이어 구성)가 기존 복사본들과 동일하므로 state_dict 키가 일치한다.
- 즉 기존에 저장된 best_bicep_3d.pth, best_lower_motion.pth 등을 그대로 로드할 수 있다.

사용:
    from common.models import BicepEMGModel, LowerBodyEMGModel
"""
import torch
import torch.nn as nn
import numpy as np


# ============================================================
# 덤벨컬 (이두근) EMG 모델
# ============================================================
class SelfAttention(nn.Module):
    """잔차 연결 Self-Attention 블록."""
    def __init__(self, hidden_dim, num_heads=4, dropout=0.1):
        super().__init__()
        self.attention = nn.MultiheadAttention(hidden_dim, num_heads, dropout=dropout, batch_first=True)
        self.norm = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x):
        attn_out, _ = self.attention(x, x, x)
        return self.norm(x + self.dropout(attn_out))


class BicepEMGModel(nn.Module):
    """덤벨컬 이두박근 EMG 모델 (좌우 독립 출력)."""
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


# ============================================================
# 스쿼트 / 사이드런지 (하체) EMG 모델
# ============================================================
class MuscleSynergyLayer(nn.Module):
    """근육 협응(synergy) 레이어 — 근육 간 cross-attention."""
    def __init__(self, n_muscles=6, hidden_dim=32):
        super().__init__()
        self.muscle_embed = nn.Linear(1, hidden_dim)
        self.cross_attn = nn.MultiheadAttention(
            embed_dim=hidden_dim, num_heads=2, batch_first=True, dropout=0.1
        )
        self.norm = nn.LayerNorm(hidden_dim)
        self.output_proj = nn.Linear(hidden_dim, 1)

    def forward(self, x):
        B, T, M = x.shape
        x_flat = x.reshape(B * T, M, 1)
        embedded = self.muscle_embed(x_flat)
        attn_out, _ = self.cross_attn(embedded, embedded, embedded)
        embedded = self.norm(embedded + attn_out)
        out = self.output_proj(embedded).squeeze(-1)
        return out.reshape(B, T, M)


class LowerBodyEMGModel(nn.Module):
    """스쿼트/사이드런지 하체 EMG 모델."""
    def __init__(self, input_dim, output_dim, hidden_dim, num_heads, num_layers,
                 dropout=0.1, seq_len=30):
        super().__init__()
        self.input_proj = nn.Linear(input_dim, hidden_dim)
        self.pos_embed = nn.Parameter(torch.randn(1, seq_len, hidden_dim) * 0.02)
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=hidden_dim, nhead=num_heads,
            dim_feedforward=hidden_dim * 4, dropout=dropout, batch_first=True
        )
        self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        self.pre_output = nn.Linear(hidden_dim, output_dim)
        self.sigmoid_pre = nn.Sigmoid()
        self.synergy = MuscleSynergyLayer(n_muscles=output_dim, hidden_dim=32)
        self.sigmoid_final = nn.Sigmoid()

    def forward(self, x):
        x = self.input_proj(x) + self.pos_embed
        x = self.encoder(x)
        pre_emg = self.sigmoid_pre(self.pre_output(x))
        synergy_out = self.synergy(pre_emg)
        return self.sigmoid_final(synergy_out)


# ============================================================
# 기하 유틸 (관절 좌표 계산)
# ============================================================
def compute_angle(p1: np.ndarray, p2: np.ndarray, p3: np.ndarray) -> float:
    """세 점 사이 각도의 코사인값 (p2가 vertex)."""
    v1, v2 = p1 - p2, p3 - p2
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-8 or n2 < 1e-8:
        return 1.0
    return np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0)


def compute_unit_vector(p1: np.ndarray, p2: np.ndarray) -> np.ndarray:
    """두 점 사이 단위 벡터."""
    v = p2 - p1
    n = np.linalg.norm(v)
    return v / n if n > 1e-8 else np.zeros(3)


def compute_distance(p1: np.ndarray, p2: np.ndarray) -> float:
    """두 점 사이 거리."""
    return np.linalg.norm(p2 - p1)
