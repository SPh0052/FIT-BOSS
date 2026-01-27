import socket
import json
import torch
import numpy as np
from collections import deque
import sys
import os

# MIA 모델 라이브러리 경로 추가 (현재 projects 폴더 기준)
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))
import musclesinaction.models.modelposetoemg as transmodelposetoemg

# 1. 설정 및 장치 확인
device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
UDP_IP = "0.0.0.0"
UDP_PORT = 5005

# MIA 모델은 30프레임의 연속된 동작을 보고 근육을 예측합니다.
frame_buffer = deque(maxlen=30) 

# 2. MIA 모델 로드 함수
def load_mia_model():
    print("MIA 모델 로딩 중...")
    model_args = {
        'threed': 'False', 'num_tokens': 50, 'dim_model': 128, 'num_classes': 20,
        'num_heads': 16, 'classif': False, 'num_encoder_layers': 8,
        'num_decoder_layers': 3, 'dropout_p': 0.1, 'device': str(device),
        'embedding': True, 'step': 30
    }
    model = transmodelposetoemg.TransformerEnc(**model_args)
    
    # 이전에 클로드가 변환해준 가중치 파일 경로 (본인 경로에 맞게 수정 가능)
    ckpt_path = os.path.join(os.path.dirname(__file__), '../pretrained-checkpoints/generalization_new_cond_clean_posetoemg/model_100.pth')
    # weights_only=False 옵션을 추가하여 보안 필터를 해제합니다.
    checkpoint = torch.load(ckpt_path, map_location=device, weights_only=False)

    # 3D 가중치를 2D로 변환하는 로직 (필요시)
    state_dict = checkpoint['my_model']
    if state_dict['conv1.weight'].shape[2] == 75:
        old_w = state_dict['conv1.weight']
        new_w = torch.zeros(126, 1, 50, 9)
        for j in range(25):
            new_w[:, :, j*2, :] = old_w[:, :, j*3, :]
            new_w[:, :, j*2+1, :] = old_w[:, :, j*3+1, :]
        state_dict['conv1.weight'] = new_w

    model.load_state_dict(state_dict, strict=False)
    model.to(device)
    model.eval()
    print("모델 로드 완료!")
    return model

model = load_mia_model()
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.bind((UDP_IP, UDP_PORT))

print(f"WSL 추론 서버 가동 중... (GPU: {device})")

# MediaPipe의 33개 관절 중 MIA(SMPL)의 25개 관절에 대응하는 인덱스 맵입니다.
MP_TO_SMPL = [
    0, 11, 12, 23, 24, 25, 26, 27, 28, 29, 30, 31, 32, # 주요 몸통/하체
    11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22     # 팔/어깨 등
]

try:
    while True:
        # 데이터 수신 (전신 좌표는 패킷이 크므로 8192 이상 권장)
        data, addr = sock.recvfrom(8192)
        msg = json.loads(data.decode())
        
        # 윈도우에서 보낸 33개 전체 관절 리스트 가져오기
        all_landmarks = msg.get('all_landmarks')
        
        current_pose = np.zeros(50)
        
        # [2] 전신 좌표(33개)를 모델 입력용(25개/50차원)으로 재조립
        if all_landmarks and len(all_landmarks) >= 33:
            for i in range(25):
                mp_idx = MP_TO_SMPL[i]  # 33개 중 필요한 인덱스 선택
                current_pose[i*2] = all_landmarks[mp_idx][0]     # x
                current_pose[i*2+1] = all_landmarks[mp_idx][1]   # y
        else:
            # 예외 처리: 만약 데이터가 없으면 기존처럼 3개만이라도 채움
            current_pose[24:26] = msg.get('r_shoulder', [0,0])[:2]
            current_pose[28:30] = msg.get('r_elbow', [0,0])[:2]
            current_pose[32:34] = msg.get('r_wrist', [0,0])[:2]

        frame_buffer.append(current_pose)
        
        # [3] 추론 수행 (30프레임 쌓였을 때)
        if len(frame_buffer) == 30:
            input_seq = np.array(frame_buffer)
            input_tensor = torch.tensor(input_seq, dtype=torch.float32).unsqueeze(0).to(device)
            cond = torch.tensor([[0.5]]).to(device)
            
            with torch.no_grad():
                emg_output = model(input_tensor, cond)
            
            bicep_val = emg_output[0, 7, -1].item() 
            
            # 결과 출력 및 윈도우 역전송
            print(f"Full-Body -> Angle: {msg['elbow_angle']:.1f}° | Bicep: {bicep_val:.2f}")
            result_data = json.dumps({"bicep_emg": bicep_val}).encode()
            sock.sendto(result_data, addr)

except KeyboardInterrupt:
    print("\n수신 중단")
finally:
    sock.close()