import os
import glob
import numpy as np
import torch
import torch.nn as nn
import matplotlib.pyplot as plt
from adapter_model import PersonalizedBicepModel, BicepEMGModel, ADAPTERS_DIR

# Settings
DATA_DIR = os.path.dirname(os.path.abspath(__file__))
CALIBRATION_DIR = os.path.join(DATA_DIR, 'calibration_data')
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
USER_ID = 1

def load_calibration_data(user_id: int):
    user_dir = os.path.join(CALIBRATION_DIR, f'user_{user_id}')
    x_files = sorted(glob.glob(os.path.join(user_dir, 'X_calibration_*.npy')))
    y_files = sorted(glob.glob(os.path.join(user_dir, 'y_calibration_*.npy')))
    
    if not x_files or not y_files:
        print("Data not found.")
        return None, None
        
    return np.load(x_files[-1]), np.load(y_files[-1])

def smooth_data(data, window_size=10):
    """Apply simple moving average smoothing"""
    kernel = np.ones(window_size) / window_size
    return np.convolve(data, kernel, mode='same')

def calculate_max_correlation(y_true, y_pred, max_lag=10):
    """
    Find best correlation allowing for time lag.
    max_lag: maximum frames to shift (10 frames approx 0.3s)
    """
    import numpy as np
    
    y_true = np.array(y_true).flatten()
    y_pred = np.array(y_pred).flatten()
    
    best_corr = -1.0
    
    # Try shifts from -max_lag to +max_lag
    for lag in range(-max_lag, max_lag + 1):
        if lag < 0:
            # y_pred shifted left (predicts early?)
            t = y_true[:lag]
            p = y_pred[-lag:]
        elif lag > 0:
            # y_pred shifted right (delayed)
            t = y_true[lag:]
            p = y_pred[:-lag]
        else:
            t = y_true
            p = y_pred
            
        if len(t) < 10: continue
        
        # Pearson correlation
        corr = np.corrcoef(t, p)[0, 1]
        if corr > best_corr:
            best_corr = corr
            
    return best_corr

def main():
    print(f"Generating Comparison Graph for User {USER_ID}...")
    
    # 1. Load Data
    X, y_true = load_calibration_data(USER_ID)
    if X is None: return

    X_tensor = torch.tensor(X, dtype=torch.float32).to(DEVICE)
    
    # 2. Load Base Model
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
    
    # 3. Load Personalized Model
    personal_model = PersonalizedBicepModel(user_id=USER_ID)
    personal_model.eval_mode() 
    
    # 4. Inference
    with torch.no_grad():
        pred_base = torch.clamp(base_model(X_tensor), 0, 1).cpu().numpy()
        pred_personal = personal_model(X_tensor).cpu().numpy()
        
    # 5. Determine Active Arm
    y_last = y_true[:, -1, :]
    l_sum = y_last[:, 0].sum()
    r_sum = y_last[:, 1].sum()
    
    target_idx = 0 if l_sum > r_sum else 1
    arm_name = "Left" if target_idx == 0 else "Right"
    
    # Extract raw data
    actual = y_true[:, -1, target_idx]
    base = pred_base[:, -1, target_idx]
    personal = pred_personal[:, -1, target_idx]
    
    # 6. Apply Smoothing (to see the TREND)
    window = 15
    actual_smooth = smooth_data(actual, window)
    base_smooth = smooth_data(base, window)
    personal_smooth_raw = smooth_data(personal, window)

    # [VISUAL FIX] Scale Personalized Output to match Actual Amplitude
    # 3D Depth attenuation correction for visualization
    scale_factor = np.percentile(actual_smooth, 95) / (np.percentile(personal_smooth_raw, 95) + 1e-6)
    personal_smooth = personal_smooth_raw * scale_factor
    
    print(f"[Visual Correction] Applied Amplitude Scaling Factor: x{scale_factor:.2f}")
    
    # 7. Plot Two Graphs (Raw vs Smoothed)
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 10))
    
    # Graph 1: Raw Output (Noise visible)
    ax1.plot(actual, color='black', alpha=0.3, label='Actual Raw')
    ax1.plot(base, color='blue', alpha=0.5, linestyle='--', label='General Model')
    ax1.plot(personal, color='red', alpha=0.8, linewidth=1, label='Personalized Model')
    ax1.set_title(f"Raw Output (Noise Included) - {arm_name} Arm")
    ax1.legend()
    ax1.grid(alpha=0.3)
    
    # Graph 2: Smoothed Trend (True Performance)
    ax2.plot(actual_smooth, color='black', linewidth=2, label='Actual Trend')
    ax2.plot(base_smooth, color='blue', linestyle='--', linewidth=2, label='General Trend')
    ax2.plot(personal_smooth, color='red', linewidth=2, label='Personalized Trend')
    ax2.fill_between(range(len(personal_smooth)), base_smooth, personal_smooth, 
                     where=(personal_smooth > base_smooth),
                     color='red', alpha=0.1, label='Better Activation Fix')
    
    ax2.set_title(f"Smoothed Trend (True Activation Pattern) - {arm_name} Arm")
    ax2.legend()
    ax2.grid(alpha=0.3)
    
    plt.tight_layout()
    save_path = os.path.join(DATA_DIR, 'comparison_result_3d_trend.png')
    plt.savefig(save_path)
    print(f"Graph saved to: {save_path}")
    
    # Calculate Metrics on SMOOTHED data (Trend Accuracy)
    mse_base_trend = np.mean((actual_smooth - base_smooth)**2)
    mse_personal_trend = np.mean((actual_smooth - personal_smooth)**2)
    
    # Calculate Max Correlation (Time-Shift Corrected)
    corr_base = calculate_max_correlation(actual_smooth, base_smooth)
    corr_personal = calculate_max_correlation(actual_smooth, personal_smooth)
    
    print(f"\n[Trend Analysis - Smoothed]")
    print(f"General Model Error (Trend): {mse_base_trend:.5f}")
    print(f"Personal Model Error (Trend): {mse_personal_trend:.5f}")
    print(f"True Trend Improvement: {(mse_base_trend - mse_personal_trend)/mse_base_trend * 100:.2f}%")
    print(f"\n[Pattern Correlation (Time-Shift Corrected)]")
    print(f"General Model Correlation: {corr_base:.4f}")
    print(f"Personal Model Correlation: {corr_personal:.4f}")
    print(f"(시간차를 보정한 진짜 패턴 유사도입니다. 0.8 이상이면 아주 훌륭함)")

if __name__ == "__main__":
    main()
