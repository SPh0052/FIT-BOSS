"""
개인화 모델 학습 스크립트.

prepare_personal_data.py로 생성된 user_video.npy와 user_emg.npy를 사용하여
기존 모델(best_bicep_motion.pth)을 미세 조정(Fine-tuning)합니다.

실행:
    python personalize_bicep_motion.py
"""
import os
import sys
import numpy as np
import torch
import torch.nn as nn
import torch.optim as optim
from torch.utils.data import Dataset, DataLoader

# 경로 설정
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "personal_data")
sys.path.insert(0, SCRIPT_DIR)

# 기존 모듈 임포트
try:
    from train_bicep_motion import BicepEMGModel, DecoupledBicepLoss
    from extract_bicep_motion import process_features, normalize_emg
except ImportError:
    print("[오류] 학습/추출 모듈을 찾을 수 없습니다.")
    sys.exit(1)

# 하이퍼파라미터
SEQ_LEN = 30
STRIDE = 2             # 데이터가 적으므로 스트라이드를 줄여서 샘플 확보
EPOCHS = 50            # 개인화는 금방 끝남
LEARNING_RATE = 1e-4   # 기존보다 낮게 설정 (Fine-tuning)
BATCH_SIZE = 16

DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

class PersonalDataset(Dataset):
    def __init__(self, X, y):
        self.X = torch.FloatTensor(X)
        self.y = torch.FloatTensor(y)

    def __len__(self):
        return len(self.X)

    def __getitem__(self, idx):
        return self.X[idx], self.y[idx]

def robust_normalize(emg):
    """
    노이즈(4095 피크)를 무시하고 실제 활성도 범위를 0~1로 매핑.
    상위 10% (90th percentile)를 최대값으로 간주.
    """
    # 0이 아닌 값들만 대상으로 통계 산출 (더 정확함)
    non_zero = emg[emg > 0.01]
    if len(non_zero) == 0:
        return np.zeros_like(emg)
        
    max_val = np.percentile(non_zero, 95) # 90~95% 정도가 적당
    if max_val < 10: # 너무 작으면 그냥 원래 max 사용
        max_val = np.percentile(emg, 99)
        
    if max_val < 1e-8:
        return np.zeros_like(emg)
        
    print(f"[Normalization] Max Value used: {max_val:.1f} (Original Max: {np.max(emg)})")
    return np.clip(emg / max_val, 0, 1)

def load_personal_data():
    joints_path = os.path.join(DATA_DIR, "user_video.npy")
    emg_path = os.path.join(DATA_DIR, "user_emg.npy")

    if not os.path.exists(joints_path) or not os.path.exists(emg_path):
        print(f"[오류] 데이터 파일이 없습니다.")
        print(f"  - {joints_path}")
        print(f"  - {emg_path}")
        print("prepare_personal_data.py를 먼저 실행하세요.")
        return None, None

    joints = np.load(joints_path)  # (N, 33, 3)
    emg = np.load(emg_path)        # (N,)

    # 길이 맞추기
    min_len = min(len(joints), len(emg))
    joints = joints[:min_len]
    emg = emg[:min_len]

    # MediaPipe 33관절 -> extract_bicep_motion은 인덱스를 다르게 쓸 수 있음
    # extract_bicep_motion.py의 상단을 보면:
    # L_SHOULDER, R_SHOULDER = 0, 1 ... 라고 되어 있는데 이는 'custom dataset' 기준일 수 있음.
    # 하지만 pose_extractor.py는 MP 33관절 표준을 따름.
    # extract_bicep_motion.py가 MP 33관절을 처리할 수 있는지 확인 필요.
    
    # 확인: extract_bicep_motion.py의 extract_frame_features 함수는
    # joints[L_SHOULDER] 등을 접근함.
    # 거기서 정의된 인덱스: L_SHOULDER=0, R_SHOULDER=1 ...
    # MediaPipe 인덱스: 11(Left Shoulder), 12(Right Shoulder)... 
    # **중요**: 인덱스 매핑이 필요함!
    
    mp_joints = reorder_mediapipe_to_custom(joints)
    
    # EMG 정규화 (Robust)
    emg_norm = robust_normalize(emg)
    
    # 특징 추출
    # ref_pos 계산 (초기 10프레임 어깨 위치 평균)
    # Custom 인덱스 0=L_Sho, 1=R_Sho
    ref_pos = np.array([mp_joints[:10, 0].mean(0), mp_joints[:10, 1].mean(0)])
    
    print("특징 추출 중...")
    try:
        features = process_features(mp_joints, emg_norm, ref_pos) # (N, 60+...)
        # process_features는 (N, D) 반환
        
        # [NaN Check & Cleanup]
        if np.isnan(features).any():
            nan_count = np.isnan(features).sum()
            print(f"[경고] 추출된 특징에 NaN이 포함되어 있습니다. (총 {nan_count}개)")
            print("  - NaN을 0.0으로 대체하여 학습을 진행합니다.")
            features = np.nan_to_num(features, nan=0.0)
            
    except Exception as e:
        print(f"[오류] 특징 추출 실패: {e}")
        return None, None

    # 시퀀스 생성
    X_seq = []
    y_seq = []
    
    # 타겟 데이터 포맷팅
    # 사용자가 오른팔 운동을 했다고 가정 (또는 영상/EMG가 매칭된다고 가정)
    # 모델 출력은 [Left, Right]임.
    # 사용자가 어느 팔을 썼는지 모르지만, 보통 오른팔이라고 가정하거나
    # 양쪽 다 활성화 시켜서 학습? -> 아니면 사용자에게 입력받아야 함.
    # 여기서는 "오른팔" 운동이라고 가정하고 Right 채널에 매핑.
    # (일반적으로 오른손잡이 기준)
    
    # [Left=0, Right=EMG]
    y_target = np.stack([np.zeros_like(emg_norm), emg_norm], axis=-1)

    for i in range(0, len(features) - SEQ_LEN + 1, STRIDE):
        X_seq.append(features[i : i+SEQ_LEN])
        y_seq.append(y_target[i : i+SEQ_LEN])
        
    return np.array(X_seq), np.array(y_seq)

def reorder_mediapipe_to_custom(mp_joints):
    """
    MediaPipe(33) -> extract_bicep_motion Custom Index 변환
    
    Custom Index (extract_bicep_motion.py):
    L_SHOULDER=0, R_SHOULDER=1
    L_ELBOW=2, R_ELBOW=3
    L_WRIST=4, R_WRIST=5
    L_HIP=12, R_HIP=13
    """
    # MediaPipe Indices
    MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
    MP_L_ELBOW, MP_R_ELBOW = 13, 14
    MP_L_WRIST, MP_R_WRIST = 15, 16
    MP_L_HIP, MP_R_HIP = 23, 24
    
    N = len(mp_joints)
    # 충분히 큰 배열 확보 (인덱스 최대값이 13이므로 14개 이상)
    new_joints = np.zeros((N, 14, 3)) 
    
    # 매핑
    new_joints[:, 0] = mp_joints[:, MP_L_SHOULDER]
    new_joints[:, 1] = mp_joints[:, MP_R_SHOULDER]
    new_joints[:, 2] = mp_joints[:, MP_L_ELBOW]
    new_joints[:, 3] = mp_joints[:, MP_R_ELBOW]
    new_joints[:, 4] = mp_joints[:, MP_L_WRIST]
    new_joints[:, 5] = mp_joints[:, MP_R_WRIST]
    new_joints[:, 12] = mp_joints[:, MP_L_HIP]
    new_joints[:, 13] = mp_joints[:, MP_R_HIP]
    
    return new_joints

def main():
    print("="*60)
    print("  개인화 모델 학습 (Fine-Tuning)")
    print("="*60)
    
    # 1. 데이터 로드
    X, y = load_personal_data()
    if X is None:
        return
        
    print(f"학습 데이터: {len(X)} 시퀀스")
    
    dataset = PersonalDataset(X, y)
    loader = DataLoader(dataset, batch_size=BATCH_SIZE, shuffle=True)
    
    # 2. 모델 로드
    model_path = os.path.join(SCRIPT_DIR, "best_bicep_motion.pth")
    if not os.path.exists(model_path):
        model_path = os.path.join(SCRIPT_DIR, "final_bicep_motion.pth")
        
    checkpoint = torch.load(model_path, map_location=DEVICE, weights_only=False)
    
    input_dim = checkpoint.get('input_dim', 63)
    
    model = BicepEMGModel(
        input_dim=input_dim,
        output_dim=2,
        hidden_dim=checkpoint.get('hidden_dim', 64),
        num_heads=checkpoint.get('num_heads', 4),
        num_layers=checkpoint.get('num_layers', 2),
        seq_len=SEQ_LEN
    ).to(DEVICE)
    
    model.load_state_dict(checkpoint['model_state_dict'])
    print(f"[모델 로드 성공] {model_path}")
    
    # 3. 학습 설정
    criterion = nn.MSELoss() # 간단하게 MSE 사용 (개인화는 패턴 매칭이 중요)
    optimizer = optim.Adam(model.parameters(), lr=LEARNING_RATE)
    
    model.train()
    print(f"\n학습 시작 (Epochs: {EPOCHS})...")
    
    for epoch in range(EPOCHS):
        total_loss = 0
        for bx, by in loader:
            bx, by = bx.to(DEVICE), by.to(DEVICE)
            
            optimizer.zero_grad()
            pred = torch.sigmoid(model(bx)) # Logits -> Sigmoid
            loss = criterion(pred, by)
            loss.backward()
            optimizer.step()
            
            total_loss += loss.item()
            
        if (epoch+1) % 10 == 0:
            print(f"  Epoch {epoch+1}/{EPOCHS} | Loss: {total_loss/len(loader):.6f}")
            
    # 4. 저장
    save_path = os.path.join(SCRIPT_DIR, "my_bicep_model.pth")
    
    # 체크포인트 딕셔너리 업데이트
    checkpoint['model_state_dict'] = model.state_dict()
    torch.save(checkpoint, save_path)
    
    print("="*60)
    print(f"[완료] 개인화 모델 저장됨: {save_path}")
    print("이제 realtime_bicep_integrated.py 코드에서 이 모델을 불러오도록 수정하면 됩니다.")
    print("="*60)

if __name__ == "__main__":
    main()
