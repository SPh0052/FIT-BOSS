import numpy as np
import os

emg_path = r"c:\Users\SSAFY\Desktop\S14P11E102\ai_models\projects\덤벨컬모델_경량화_ai모델\personal_data\user_emg.npy"
video_path = r"c:\Users\SSAFY\Desktop\S14P11E102\ai_models\projects\덤벨컬모델_경량화_ai모델\personal_data\user_video.npy"

if os.path.exists(emg_path):
    emg = np.load(emg_path)
    print(f"EMG Shape: {emg.shape}")
    print(f"EMG Type: {emg.dtype}")
    print(f"EMG Sample: {emg[:5]}")
else:
    print("EMG file not found")

if os.path.exists(video_path):
    vid = np.load(video_path)
    print(f"Video Shape: {vid.shape}")
else:
    print("Video file not found")
