import os
import sys
import torch

# 라이브러리 충돌 방지 (OpenMP, DLL 오류 방지)
# os.environ["KMP_DUPLICATE_LIB_OK"] = "TRUE"

# numpy._core 호환 패치 (torch 로드 문제 방지)
try:
    import numpy._core  # noqa: F401
except ImportError:
    try:
        import numpy.core as _np_core
        sys.modules['numpy._core'] = _np_core
    except Exception:
        pass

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
    print("  개인화 모델 vs 일반화 모델 성능 비교")
    print("="*60)
    
    # 1. 데이터 로드
    print("[1] 데이터 로드 중...")
    X_seq, y_seq = load_personal_data()
    
    if X_seq is None:
        print("[오류] 데이터를 로드할 수 없습니다.")
        return

    # y_seq는 [Left, Right] 형태. 사용자는 Right(오른팔)를 사용했다고 가정.
    y_true = y_seq[:, -1, 1] 

    # [Check for NaNs in Input]
    if np.isnan(X_seq).any():
        print(f"[경고] 입력 데이터(X_seq)에 NaN이 포함되어 있습니다. (총 {np.isnan(X_seq).sum()}개)")
        print("  - NaN을 0.0으로 대체하여 진행합니다.")
        X_seq = np.nan_to_num(X_seq, nan=0.0)
        
    if np.isnan(y_true).any():
        print(f"[경고] 타겟 데이터(y_true)에 NaN이 포함되어 있습니다.")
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
    
    # 2-2. 개인화 모델 (Personalized)
    personal_path = os.path.join(SCRIPT_DIR, "my_bicep_model.pth")
    if not os.path.exists(personal_path):
        print("[오류] 개인화 모델(my_bicep_model.pth)을 찾을 수 없습니다.")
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
    
    # [Debug] 데이터 통계 출력
    print("\n[Debug] Data Statistics:")
    print(f"  X_seq: min={X_seq.min():.4f}, max={X_seq.max():.4f}, mean={X_seq.mean():.4f}, shape={X_seq.shape}")
    print(f"  y_true: min={y_true.min():.4f}, max={y_true.max():.4f}, mean={y_true.mean():.4f}")

    # 3. 추론 실행
    print("\n[3] 추론 실행 중...")
    pred_gen_full = evaluate_model(model_gen, X_seq) # (N, output_dim)
    
    # 개인화 모델 디버깅을 위해 로짓 확인
    model_per.eval()
    with torch.no_grad():
        sample_batch = torch.FloatTensor(X_seq[:32]).to(DEVICE)
        raw_out = model_per(sample_batch)
        print(f"  [Debug] Personalized Model Raw Output (First Batch): min={raw_out.min():.4f}, max={raw_out.max():.4f}")
        if torch.isnan(raw_out).any():
            print("  [CRITICAL] Personalized Model produces NaNs! Model weights might be broken.")
    
    pred_per_full = evaluate_model(model_per, X_seq) # (N, output_dim)
    
    # 마지막 시점, Right 채널만 추출 (Many-to-Many 구조이므로 마지막 시점이 해당 시퀀스의 최신 예측값)
    # pred_gen_full shape: (N, SeqLen, 2)
    pred_gen = pred_gen_full[:, -1, 1] 
    pred_per = pred_per_full[:, -1, 1]
    
    print(f"  Gen Model Pred Stats: min={pred_gen.min():.4f}, max={pred_gen.max():.4f}, mean={pred_gen.mean():.4f}")
    print(f"  Per Model Pred Stats: min={pred_per.min():.4f}, max={pred_per.max():.4f}, mean={pred_per.mean():.4f}")
    
    # 4. 성능 평가 및 비교
    print("\n[4] 성능 비교 결과")
    metrics_gen = calc_detailed_metrics(y_true, pred_gen)
    metrics_per = calc_detailed_metrics(y_true, pred_per)
    
    print("-" * 65)
    print(f"{'Metric':<15} | {'General Model':<20} | {'Personalized Model':<20} | {'Improvement':<15}")
    print("-" * 65)
    
    improvement = {}
    for k in metrics_gen.keys():
        improv = metrics_gen[k] - metrics_per[k]
        if k in ['R2', 'Correlation']:
            improv = metrics_per[k] - metrics_gen[k] # 높을수록 좋음
            
        print(f"{k:<15} | {metrics_gen[k]:<20.6f} | {metrics_per[k]:<20.6f} | {improv:+.6f}")
        improvement[k] = improv
        
    print("-" * 65)
    
    # 5. 시각화
    print("\n[5] 결과 그래프 저장 중...")
    plt.figure(figsize=(12, 6))
    
    # 너무 길면 일부만 
    limit = 1000
    if len(y_true) > limit:
        print(f"  (데이터가 너무 길어 앞 {limit} 프레임만 시각화합니다)")
        y_view = y_true[:limit]
        p_gen_view = pred_gen[:limit]
        p_per_view = pred_per[:limit]
    else:
        y_view = y_true
        p_gen_view = pred_gen
        p_per_view = pred_per
        
    t = range(len(y_view))
    
    # ---------------------------------------------------------
    # 그래프 1: 실제 데이터 vs 일반 모델
    # ---------------------------------------------------------
    plt.figure(figsize=(12, 5))
    plt.plot(t, y_view, label='Actual EMG (Ground Truth)', color='gray', linewidth=1.5)
    plt.plot(t, p_gen_view, label='General Model', color='blue', alpha=0.7, linestyle='--', linewidth=2)

    plt.title("Muscle Activation: Actual EMG vs General Model")
    plt.xlabel("Time Frame")
    plt.ylabel("Normalized EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()

    save_path_gen = os.path.join(SCRIPT_DIR, "comparison_general_vs_real.png")
    plt.savefig(save_path_gen, dpi=300)
    print(f"  - 일반 모델 비교 그래프 저장 완료: {save_path_gen}")
    plt.show()

    # ---------------------------------------------------------
    # 그래프 2: 실제 데이터 vs 개인 모델
    # ---------------------------------------------------------
    plt.figure(figsize=(12, 5))
    plt.plot(t, y_view, label='Actual EMG (Ground Truth)', color='gray', linewidth=1.5)
    plt.plot(t, p_per_view, label='Personalized Model', color='red', alpha=0.8, linewidth=2)

    plt.title("Muscle Activation: Actual EMG vs Personalized Model")
    plt.xlabel("Time Frame")
    plt.ylabel("Normalized EMG Activation")
    plt.legend()
    plt.grid(True, alpha=0.3)
    plt.tight_layout()

    save_path_per = os.path.join(SCRIPT_DIR, "comparison_personal_vs_real.png")
    plt.savefig(save_path_per, dpi=300)
    print(f"  - 개인 모델 비교 그래프 저장 완료: {save_path_per}")
    plt.show()

if __name__ == "__main__":
    main()
