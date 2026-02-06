"""
개인화 데이터 준비 스크립트.

emg_video_recorder.py로 녹화된 CSV 파일을 읽어
학습용 데이터(user_video.npy, user_emg.npy)로 변환합니다.

이미 CSV에 관절 데이터와 EMG가 동기화되어 저장되어 있으므로,
동영상을 다시 분석할 필요 없이 CSV 하나만 있으면 됩니다.

사용법:
    1. camera/emg_video_recorder.py로 녹화 수행
    2. 생성된 .csv 파일을 personal_data 폴더에 'data.csv' 이름으로 복사 (또는 경로 입력)
    3. python prepare_personal_data.py 실행
"""
import os
import sys
import numpy as np
import pandas as pd
import ast

# 경로 설정
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(SCRIPT_DIR, "personal_data")
os.makedirs(DATA_DIR, exist_ok=True)

def process_recorder_csv(csv_path):
    print(f"\n[처리 중] {csv_path}")
    
    if not os.path.exists(csv_path):
        print(f"[오류] 파일이 없습니다: {csv_path}")
        return False

    try:
        df = pd.read_csv(csv_path)
        
        # 1. 관절 데이터 추출 (Video Joints)
        # CSV 헤더가 joint_0_x, joint_0_y, ... 형태라고 가정
        # (N, 33, 3) 형태로 변환해야 함
        
        joints_list = []
        emg_list = []
        
        # 컬럼 확인
        required_cols = ['emg_1', 'joint_0_x']
        for col in required_cols:
            if col not in df.columns:
                print(f"[오류] CSV 형식이 맞지 않습니다. ('{col}' 컬럼 없음)")
                print("emg_video_recorder.py로 생성된 파일인지 확인해주세요.")
                return False
        
        # 벡터화된 처리 (속도 최적화)
        # EMG: 1번 채널만 사용 (필요시 2, 3번 평균 등 수정 가능)
        # 여기서는 emg_1을 타겟 근육으로 가정
        emg_data = df['emg_1'].values.astype(np.float32)
        
        # Joints: 33개 관절 * 3좌표 (99개 컬럼)
        # 컬럼 이름 생성
        joint_cols = []
        for i in range(33):
            joint_cols.extend([f'joint_{i}_x', f'joint_{i}_y', f'joint_{i}_z'])
            
        # 해당 컬럼들이 모두 있는지 확인
        missing_cols = [c for c in joint_cols if c not in df.columns]
        if missing_cols:
            print(f"[오류] 일부 관절 데이터가 누락되었습니다: {missing_cols[:5]}...")
            return False
            
        # 데이터 추출 (N, 99)
        joints_flat = df[joint_cols].values.astype(np.float32)
        
        # (N, 33, 3)으로 Reshape
        joints_data = joints_flat.reshape(-1, 33, 3)
        
        # 저장
        np.save(os.path.join(DATA_DIR, "user_video.npy"), joints_data)
        np.save(os.path.join(DATA_DIR, "user_emg.npy"), emg_data)
        
        print(f"[성공] 데이터 변환 완료!")
        print(f"  - 관절 데이터: {joints_data.shape} -> user_video.npy")
        print(f"  - EMG 데이터 : {emg_data.shape} -> user_emg.npy")
        
        # 간단한 통계 출력
        print(f"  - EMG 평균: {np.mean(emg_data):.4f}, 최대: {np.max(emg_data):.4f}")
        return True

    except Exception as e:
        print(f"[오류] 데이터 처리 실패: {e}")
        return False

def main():
    print("="*60)
    print("  개인화 데이터 준비 도구 (CSV 변환)")
    print("="*60)
    print(f"데이터 폴더: {DATA_DIR}")
    print("  사용할 파일: emg_video_recorder.py로 생성된 .csv 파일")
    print("-" * 60)

    csv_file = input("CSV 파일명 입력 (예: recording_2025...csv): ").strip()
    
    # 확장자 자동 추가
    if not csv_file.endswith('.csv'):
        csv_file += '.csv'
        
    csv_path = os.path.join(DATA_DIR, csv_file)
    
    # 만약 입력한 경로에 없으면, recordings 폴더도 찾아봄
    if not os.path.exists(csv_path):
        # 상위/상위/camera/recordings 추정
        alt_path = os.path.join(SCRIPT_DIR, "..", "..", "camera", "recordings", csv_file)
        if os.path.exists(alt_path):
            csv_path = alt_path
            print(f"[알림] recordings 폴더에서 파일을 찾았습니다: {csv_path}")

    process_recorder_csv(csv_path)

    print("\n" + "="*60)
    print("  준비 완료! 이제 personalize_bicep_motion.py를 실행하세요.")
    print("="*60)

if __name__ == "__main__":
    main()
