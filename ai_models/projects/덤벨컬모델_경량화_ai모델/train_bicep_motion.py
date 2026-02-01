"""
덤벨컬 이두박근 EMG 모델 학습 (GPU 최적화 버전)

RTX 4070 (8GB VRAM) 최적화:
- Batch Size 256
- DataLoader num_workers=4, pin_memory=True
- Learning Rate 8e-4 (배치 스케일링)
- 학습 중 불필요한 지표 생략

실행: python train_bicep_motion.py
"""
import os
import json
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader
from pathlib import Path
import math
import time

DATA_DIR = Path(__file__).parent
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

# ========== GPU 최적화 하이퍼파라미터 ==========
BATCH_SIZE = 256          # 64 → 256 (VRAM 8GB 활용)
EPOCHS = 200
LEARNING_RATE = 8e-4      # 3e-4 → 8e-4 (배치 4배 증가에 따른 스케일링)
WEIGHT_DECAY = 1e-4
WARMUP_EPOCHS = 10        # 15 → 10 (빠른 웜업)

# DataLoader 최적화
NUM_WORKERS = 4           # 병렬 데이터 로딩
PIN_MEMORY = True         # GPU 전송 최적화

# 모델 파라미터
SEQ_LEN = 30
INPUT_DIM = 60
OUTPUT_DIM = 2  # 좌/우 이두박근 분리: [left_bicep, right_bicep]
HIDDEN_DIM = 64
NUM_HEADS = 4
NUM_LAYERS = 2
DROPOUT = 0.2

# 피크 손실 설정
PEAK_WEIGHT = 3.0
PEAK_THRESHOLD = 0.4
FOCAL_GAMMA = 2.0
HUBER_DELTA = 0.1

# 로깅 간격 (속도 최적화)
LOG_INTERVAL = 20         # 20 에폭마다 출력
VAL_INTERVAL = 5          # 5 에폭마다 검증


class EMGDataset(Dataset):
    def __init__(self, X, y):
        self.X = torch.tensor(X, dtype=torch.float32)
        if len(y.shape) == 2:
            y = y[:, :, np.newaxis]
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
    """
    좌우 완전 독립 출력 모델 (Decoupled Output)

    핵심: 왼팔/오른팔 출력이 서로 영향을 주지 않도록
    각각 독립적인 출력 헤드를 사용하여 Sigmoid 활성화

    출력: [Left_Bicep, Right_Bicep] - 각각 0~1 범위
    """
    def __init__(self, input_dim, output_dim, hidden_dim, num_heads, num_layers, dropout=0.2, seq_len=30):
        super().__init__()

        self.input_proj = nn.Sequential(
            nn.Linear(input_dim, hidden_dim),
            nn.LayerNorm(hidden_dim),
            nn.GELU(),
            nn.Dropout(dropout)
        )

        self.pos_embed = nn.Parameter(torch.randn(1, seq_len, hidden_dim) * 0.02)

        encoder_layer = nn.TransformerEncoderLayer(
            d_model=hidden_dim, nhead=num_heads,
            dim_feedforward=hidden_dim * 2, dropout=dropout,
            batch_first=True, activation='gelu'
        )
        self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)

        self.self_attention = SelfAttention(hidden_dim, num_heads, dropout)

        # ========== 좌우 독립 출력 헤드 (Decoupled) ==========
        # 왼팔 전용 출력 헤드
        self.left_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim // 2, hidden_dim // 4),
            nn.GELU(),
            nn.Dropout(dropout / 2),
            nn.Linear(hidden_dim // 4, 1)  # 왼팔만
        )

        # 오른팔 전용 출력 헤드
        self.right_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2),
            nn.GELU(),
            nn.Dropout(dropout),
            nn.Linear(hidden_dim // 2, hidden_dim // 4),
            nn.GELU(),
            nn.Dropout(dropout / 2),
            nn.Linear(hidden_dim // 4, 1)  # 오른팔만
        )

        # 피크 감지 헤드
        self.peak_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 4),
            nn.GELU(),
            nn.Linear(hidden_dim // 4, 1)
        )

    def forward(self, x, return_peak=False):
        x = self.input_proj(x) + self.pos_embed
        x = self.encoder(x)
        x = self.self_attention(x)

        # 좌우 독립 출력 (서로 영향 없음!)
        left_out = self.left_head(x)    # (batch, seq, 1)
        right_out = self.right_head(x)  # (batch, seq, 1)

        # 결합: [Left, Right]
        out = torch.cat([left_out, right_out], dim=-1)  # (batch, seq, 2)

        if return_peak:
            peak_pred = self.peak_head(x)
            return out, peak_pred

        return out


class DecoupledBicepLoss(nn.Module):
    """
    좌우 독립 손실 함수 (Anti-Crosstalk)

    핵심 전략:
    1. 각 채널(Left/Right)을 완전히 독립적으로 계산
    2. 한쪽이 활성화될 때 반대쪽이 낮게 유지되도록 유도
    3. 베이스라인 영역(0.01~0.05)에서의 정확도 강화
    """
    def __init__(self, delta=0.1, peak_weight=3.0, peak_threshold=0.4, gamma=2.0,
                 baseline_max=0.05, crosstalk_weight=0.5):
        super().__init__()
        self.delta = delta
        self.peak_weight = peak_weight
        self.peak_threshold = peak_threshold
        self.gamma = gamma
        self.baseline_max = baseline_max
        self.crosstalk_weight = crosstalk_weight

    def forward(self, pred_logits, target, peak_logits=None):
        # Logits → 확률 변환
        pred = torch.sigmoid(pred_logits)

        # ========== 1. 채널별 독립 손실 ==========
        diff = pred - target
        abs_diff = torch.abs(diff)

        quadratic = torch.clamp(abs_diff, max=self.delta)
        linear = abs_diff - quadratic
        huber = 0.5 * quadratic ** 2 + self.delta * linear

        # Focal weight
        pt = 1 - abs_diff.clamp(max=1.0)
        focal_weight = (1 - pt) ** self.gamma

        # 가중치: 피크 영역 강조
        weights = torch.ones_like(target)
        peak_mask = target > self.peak_threshold
        weights[peak_mask] = self.peak_weight

        mid_mask = (target > 0.3) & (target <= self.peak_threshold)
        weights[mid_mask] = self.peak_weight * 0.5

        # 베이스라인 영역도 정확하게 학습 (중요!)
        baseline_mask = target <= self.baseline_max
        weights[baseline_mask] = 1.5  # 베이스라인 정확도 강화

        main_loss = (huber * weights * focal_weight).mean()

        # ========== 2. Anti-Crosstalk 손실 ==========
        # 한쪽 타겟이 높을 때, 반대쪽 예측이 낮아야 함
        left_target = target[..., 0]   # (batch, seq)
        right_target = target[..., 1]
        left_pred = pred[..., 0]
        right_pred = pred[..., 1]

        # 오른팔 활성 시 왼팔 예측이 낮아야 함
        right_active = (right_target > self.peak_threshold).float()
        left_should_low = right_active * torch.relu(left_pred - self.baseline_max)

        # 왼팔 활성 시 오른팔 예측이 낮아야 함
        left_active = (left_target > self.peak_threshold).float()
        right_should_low = left_active * torch.relu(right_pred - self.baseline_max)

        crosstalk_loss = (left_should_low.mean() + right_should_low.mean()) * self.crosstalk_weight

        # ========== 3. 피크 손실 ==========
        if peak_logits is not None:
            target_max = target.max(dim=-1, keepdim=True)[0]
            peak_target = (target_max > self.peak_threshold).float()
            peak_loss = nn.functional.binary_cross_entropy_with_logits(peak_logits, peak_target)
            return main_loss + crosstalk_loss + 0.1 * peak_loss

        return main_loss + crosstalk_loss


def get_scheduler(optimizer, warmup, total, steps_per_epoch):
    def lr_lambda(step):
        epoch = step / steps_per_epoch
        if epoch < warmup:
            return epoch / warmup
        progress = (epoch - warmup) / (total - warmup)
        return 0.5 * (1 + math.cos(math.pi * progress))
    return torch.optim.lr_scheduler.LambdaLR(optimizer, lr_lambda)


def train_epoch(model, loader, criterion, optimizer, scheduler, device):
    """학습 - 속도 최적화 (불필요한 계산 제거)"""
    model.train()
    total_loss = 0
    num_batches = 0

    for X, y in loader:
        X, y = X.to(device, non_blocking=True), y.to(device, non_blocking=True)

        optimizer.zero_grad(set_to_none=True)  # 더 빠름
        pred, peak_pred = model(X, return_peak=True)
        loss = criterion(pred, y, peak_pred)
        loss.backward()

        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        optimizer.step()
        scheduler.step()

        total_loss += loss.item()
        num_batches += 1

    return total_loss / num_batches


def validate(model, loader, criterion, device):
    """검증 - 필요할 때만 실행"""
    model.eval()
    total_loss = 0
    num_batches = 0

    with torch.no_grad():
        for X, y in loader:
            X, y = X.to(device, non_blocking=True), y.to(device, non_blocking=True)
            pred = model(X)
            loss = criterion(pred, y)
            total_loss += loss.item()
            num_batches += 1

    return total_loss / num_batches


def main():
    print("=" * 60)
    print("덤벨컬 EMG 모델 학습 (GPU 최적화)")
    print("=" * 60)
    print(f"Device: {DEVICE}")

    if torch.cuda.is_available():
        print(f"GPU: {torch.cuda.get_device_name(0)}")
        print(f"VRAM: {torch.cuda.get_device_properties(0).total_memory / 1024**3:.1f} GB")

    print(f"\n[최적화 설정]")
    print(f"  Batch Size: {BATCH_SIZE}")
    print(f"  Learning Rate: {LEARNING_RATE}")
    print(f"  DataLoader Workers: {NUM_WORKERS}")
    print(f"  Pin Memory: {PIN_MEMORY}")

    # 데이터 로드
    print("\n데이터 로드...")
    X_train = np.load(DATA_DIR / "X_train_motion.npy")
    y_train = np.load(DATA_DIR / "y_train_motion.npy")
    X_val = np.load(DATA_DIR / "X_val_motion.npy")
    y_val = np.load(DATA_DIR / "y_val_motion.npy")

    print(f"Train: {X_train.shape}, Val: {X_val.shape}")

    actual_input_dim = X_train.shape[-1]
    print(f"입력 차원: {actual_input_dim}")

    # DataLoader 최적화
    train_dataset = EMGDataset(X_train, y_train)
    val_dataset = EMGDataset(X_val, y_val)

    train_loader = DataLoader(
        train_dataset,
        batch_size=BATCH_SIZE,
        shuffle=True,
        num_workers=NUM_WORKERS,
        pin_memory=PIN_MEMORY,
        persistent_workers=True,  # 워커 재사용
        prefetch_factor=2         # 미리 로드
    )

    val_loader = DataLoader(
        val_dataset,
        batch_size=BATCH_SIZE,
        shuffle=False,
        num_workers=NUM_WORKERS,
        pin_memory=PIN_MEMORY,
        persistent_workers=True
    )

    print(f"배치 수: Train={len(train_loader)}, Val={len(val_loader)}")

    # 모델
    model = BicepEMGModel(
        actual_input_dim, OUTPUT_DIM, HIDDEN_DIM,
        NUM_HEADS, NUM_LAYERS, DROPOUT, SEQ_LEN
    ).to(DEVICE)

    # Mixed Precision (추가 속도 향상)
    scaler = torch.cuda.amp.GradScaler() if DEVICE.type == 'cuda' else None

    print(f"파라미터: {sum(p.numel() for p in model.parameters()):,}")

    criterion = DecoupledBicepLoss(
        delta=HUBER_DELTA,
        peak_weight=PEAK_WEIGHT,
        peak_threshold=PEAK_THRESHOLD,
        gamma=FOCAL_GAMMA,
        baseline_max=0.05,       # 베이스라인 최대값
        crosstalk_weight=0.5     # 좌우 간섭 방지 가중치
    )
    optimizer = optim.AdamW(model.parameters(), lr=LEARNING_RATE, weight_decay=WEIGHT_DECAY)
    scheduler = get_scheduler(optimizer, WARMUP_EPOCHS, EPOCHS, len(train_loader))

    # 학습
    print("\n학습 시작...")
    best_val = float('inf')
    patience, patience_cnt = 30, 0
    start_time = time.time()

    for epoch in range(EPOCHS):
        epoch_start = time.time()

        # 학습 (Mixed Precision)
        model.train()
        total_loss = 0
        num_batches = 0

        for X, y in train_loader:
            X = X.to(DEVICE, non_blocking=True)
            y = y.to(DEVICE, non_blocking=True)

            optimizer.zero_grad(set_to_none=True)

            if scaler:
                with torch.cuda.amp.autocast():
                    pred, peak_pred = model(X, return_peak=True)
                    loss = criterion(pred, y, peak_pred)
                scaler.scale(loss).backward()
                scaler.unscale_(optimizer)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                scaler.step(optimizer)
                scaler.update()
            else:
                pred, peak_pred = model(X, return_peak=True)
                loss = criterion(pred, y, peak_pred)
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
                optimizer.step()

            scheduler.step()
            total_loss += loss.item()
            num_batches += 1

        train_loss = total_loss / num_batches

        # 검증 (VAL_INTERVAL 마다만)
        if (epoch + 1) % VAL_INTERVAL == 0:
            val_loss = validate(model, val_loader, criterion, DEVICE)

            if val_loss < best_val:
                best_val = val_loss
                patience_cnt = 0
                torch.save({
                    'epoch': epoch,
                    'model_state_dict': model.state_dict(),
                    'train_loss': train_loss,
                    'val_loss': val_loss,
                    'input_dim': actual_input_dim,
                    'output_dim': OUTPUT_DIM,
                    'hidden_dim': HIDDEN_DIM,
                    'num_heads': NUM_HEADS,
                    'num_layers': NUM_LAYERS,
                    'uses_logits': True,  # 모델 출력이 logits임을 표시
                }, DATA_DIR / "best_bicep_motion.pth")
            else:
                patience_cnt += VAL_INTERVAL

            if patience_cnt >= patience:
                print(f"\nEarly stopping at epoch {epoch+1}")
                break
        else:
            val_loss = None

        # 로깅 (LOG_INTERVAL 마다만)
        if (epoch + 1) % LOG_INTERVAL == 0:
            elapsed = time.time() - start_time
            epoch_time = time.time() - epoch_start
            lr = optimizer.param_groups[0]['lr']

            val_str = f"{val_loss:.6f}" if val_loss else "skip"
            print(f"Epoch {epoch+1:3d} | "
                  f"Train: {train_loss:.6f} | "
                  f"Val: {val_str} | "
                  f"Best: {best_val:.6f} | "
                  f"LR: {lr:.2e} | "
                  f"{epoch_time:.1f}s/ep | "
                  f"Total: {elapsed/60:.1f}m")

    # 최종 저장
    total_time = time.time() - start_time
    print(f"\n총 학습 시간: {total_time/60:.1f}분")

    torch.save({
        'epoch': epoch,
        'model_state_dict': model.state_dict(),
        'train_loss': train_loss,
        'val_loss': best_val,
        'input_dim': actual_input_dim,
        'output_dim': OUTPUT_DIM,
        'hidden_dim': HIDDEN_DIM,
        'num_heads': NUM_HEADS,
        'num_layers': NUM_LAYERS,
        'uses_logits': True,  # 모델 출력이 logits임을 표시
    }, DATA_DIR / "final_bicep_motion.pth")

    print(f"\n완료! Best Val Loss: {best_val:.6f}")
    print(f"저장: best_bicep_motion.pth, final_bicep_motion.pth")


if __name__ == "__main__":
    main()
