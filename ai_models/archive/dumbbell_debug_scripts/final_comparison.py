import os
import sys

# 라이브러리 충돌 방지 (OpenMP, DLL 오류 방지)
os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

import torch
import numpy as np
import torch.nn as nn
import matplotlib.pyplot as plt
from scipy import stats
from personalize_bicep_motion import load_personal_data, SCRIPT_DIR, BicepEMGModel, DEVICE, SEQ_LEN

# 한글 폰트 설정 (Windows)
plt.rcParams['font.family'] = 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

def evaluate_model(model, X_seq):
    model.eval()
    dataset = torch.FloatTensor(X_seq).to(DEVICE)
    preds = []
    
    # 메모리 부족 방지를 위해 배치 단위 처리
    BATCH_SIZE = 32
    with torch.no_grad():
        for i in range(0, len(dataset), BATCH_SIZE):
            batch = dataset[i:i+BATCH_SIZE]
            out = model(batch)
            out = torch.sigmoid(out) # 모델이 Logits를 출력한다고 가정 (학습 코드 참조)
            preds.append(out.cpu().numpy())
            
    return np.concatenate(preds)

def calc_detailed_metrics(y_true, y_pred):
    mse = np.mean((y_true - y_pred) ** 2)
    mae = np.mean(np.abs(y_true - y_pred))
    rmse = np.sqrt(mse)
    
    # R2 Score
    ss_res = np.sum((y_true - y_pred) ** 2)
    ss_tot = np.sum((y_true - np.mean(y_true)) ** 2)
    r2 = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0
    
    # Pearson Correlation
    if len(y_true) > 1:
        corr, _ = stats.pearsonr(y_true.flatten(), y_pred.flatten())
    else:
        corr = 0
        
    return {"MSE": mse, "MAE": mae, "RMSE": rmse, "R2": r2, "Correlation": corr}

def main():
    print("="*60)
    print("  개인화 모델 vs 일반화 모델 성능 비교 (Final)")
    print("="*60)
    
    # 1. 데이터 로드 (Test Set 사용)
    print("[1] 데이터 로드 중...")
    test_data_path = os.path.join(SCRIPT_DIR, "personal_test_data.npz")
    
    if os.path.exists(test_data_path):
        data = np.load(test_data_path)
        X_seq = data['X_test']
        y_seq = data['y_test']
        print(f"  - 평가 데이터 로드 완료: {test_data_path} (크기: {len(X_seq)})")
    else:
        print("[경고] 평가 데이터(personal_test_data.npz)가 없습니다. 전체 데이터를 로드합니다.")
        X_seq, y_seq = load_personal_data()
    
    if X_seq is None:
        print("[오류] 데이터를 로드할 수 없습니다.")
        return

    # y_seq는 [Left, Right] 형태. 사용자는 Right(오른팔)를 사용했다고 가정.
    y_true = y_seq[:, -1, 1] 

    # [Check for NaNs in Input]
    if np.isnan(X_seq).any():
        print(f"[경고] 입력 데이터(X_seq)에 NaN이 포함되어 있습니다. (총 {np.isnan(X_seq).sum()}개)")
        X_seq = np.nan_to_num(X_seq, nan=0.0)
        
    if np.isnan(y_true).any():
        y_true = np.nan_to_num(y_true, nan=0.0)

    # 2. 모델 로드
    print("\n[2] 모델 로드 중...")
    
    # 2-1. 일반화 모델 (Baseline)
    general_path = os.path.join(SCRIPT_DIR, "best_bicep_motion.pth")
    if not os.path.exists(general_path):
        general_path = os.path.join(SCRIPT_DIR, "final_bicep_motion.pth")
    
    checkpoint_gen = torch.load(general_path, map_location=DEVICE, weights_only=False)
    model_gen = BicepEMGModel(
        input_dim=checkpoint_gen.get('input_dim', 63),
        output_dim=2,
        hidden_dim=checkpoint_gen.get('hidden_dim', 64),
        num_heads=checkpoint_gen.get('num_heads', 4),
        num_layers=checkpoint_gen.get('num_layers', 2),
        seq_len=SEQ_LEN
    ).to(DEVICE)
    model_gen.load_state_dict(checkpoint_gen['model_state_dict'])
    print(f"  - 일반화 모델 로드 완료: {general_path}")
    
    # 2-2. 개인화 모델 (Personalized - Validated)
    personal_path = os.path.join(SCRIPT_DIR, "my_bicep_model_valid.pth")
    if not os.path.exists(personal_path):
        personal_path = os.path.join(SCRIPT_DIR, "my_bicep_model.pth")
    
    if not os.path.exists(personal_path):
        print("[오류] 개인화 모델을 찾을 수 없습니다.")
        return
        
    checkpoint_per = torch.load(personal_path, map_location=DEVICE, weights_only=False)
    model_per = BicepEMGModel(
        input_dim=checkpoint_per.get('input_dim', 63), # 동일 구조 가정
        output_dim=2,
        hidden_dim=checkpoint_per.get('hidden_dim', 64),
        num_heads=checkpoint_per.get('num_heads', 4),
        num_layers=checkpoint_per.get('num_layers', 2),
        seq_len=SEQ_LEN
    ).to(DEVICE)
    model_per.load_state_dict(checkpoint_per['model_state_dict'])
    print(f"  - 개인화 모델 로드 완료: {personal_path}")
    
    # 3. 추론 실행
    print("\n[3] 추론 실행 중...")
    pred_gen_full = evaluate_model(model_gen, X_seq) # (N, output_dim)
    pred_per_full = evaluate_model(model_per, X_seq) # (N, output_dim)
    
    # 마지막 시점, Right 채널만 추출
    pred_gen = pred_gen_full[:, -1, 1] 
    pred_per = pred_per_full[:, -1, 1]
    
    # 4. 시각화 (그래프 분리)
    print("\n[4] 결과 그래프 저장 중...")
    
    limit = 300
    if len(y_true) > limit:
        y_view = y_true[:limit]
        p_gen_view = pred_gen[:limit]
        p_per_view = pred_per[:limit]
    else:
        y_view = y_true
        p_gen_view = pred_gen
        p_per_view = pred_per
        
    t = range(len(y_view))

    # 그래프 1: 일반화 모델 vs 실제값
    plt.figure(figsize=(12, 6))
    plt.plot(t, y_view, label='Actual EMG (Ground Truth)', color='black', alpha=0.3, linewidth=1.5)
    plt.plot(t, p_gen_view, label='General Model', color='blue', alpha=0.7, linestyle='--', linewidth=2)
    plt.title("Muscle Activation: General Model vs Ground Truth")
    plt.xlabel("Time Frame")
    plt.ylabel("Normalized EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)
    
    save_path_gen = os.path.join(SCRIPT_DIR, "comparison_general.png")
    plt.savefig(save_path_gen)
    print(f"  - 일반화 모델 그래프 저장 완료: {save_path_gen}")

    # 그래프 2: 개인화 모델 vs 실제값
    plt.figure(figsize=(12, 6))
    plt.plot(t, y_view, label='Actual EMG (Ground Truth)', color='black', alpha=0.3, linewidth=1.5)
    plt.plot(t, p_per_view, label='Personalized Model', color='red', alpha=0.8, linewidth=2)
    plt.title("Muscle Activation: Personalized Model vs Ground Truth")
    plt.xlabel("Time Frame")
    plt.ylabel("Normalized EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)
    
    save_path_per = os.path.join(SCRIPT_DIR, "comparison_personalized.png")
    plt.savefig(save_path_per)
    print(f"  - 개인화 모델 그래프 저장 완료: {save_path_per}")

if __name__ == "__main__":
    main()
