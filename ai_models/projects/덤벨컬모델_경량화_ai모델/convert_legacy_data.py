import os
import sys
import pandas as pd # Use pandas for easier CSV handling

# numpy._core compatibility patch
try:
    import numpy._core  # noqa: F401
except ImportError:
    try:
        import numpy.core as _np_core
        sys.modules['numpy._core'] = _np_core
    except Exception:
        pass

import cv2
import numpy as np
import mediapipe as mp
from datetime import datetime

# Path setup
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Legacy paths
MP4_PATH = os.path.abspath(os.path.join(BASE_DIR, "../../camera/recordings/recording_20260205_172737.mp4"))
CSV_PATH = os.path.abspath(os.path.join(BASE_DIR, "../../camera/recordings/recording_20260205_172737.csv"))

# Output path
SAVE_DIR = os.path.abspath(os.path.join(BASE_DIR, "calibration_data/user_1"))
os.makedirs(SAVE_DIR, exist_ok=True)

# Mediapipe Setup
try:
    mp_pose = mp.solutions.pose
except AttributeError:
    # Fallback
    print("Warning: Standard mp.solutions.pose failed, trying python submodule...")
    import mediapipe.python.solutions.pose as mp_pose
    
pose = mp_pose.Pose(
    static_image_mode=False,
    model_complexity=1, 
    smooth_landmarks=True,
    min_detection_confidence=0.5,
    min_tracking_confidence=0.5
)

# Constants
SEQ_LEN = 30
MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
MP_L_ELBOW, MP_R_ELBOW = 13, 14
MP_L_WRIST, MP_R_WRIST = 15, 16
MP_L_HIP, MP_R_HIP = 23, 24

# --- Smoothing Class ---
class LandmarkSmoother:
    """Simple Exponential Moving Average (EMA) for landmarks"""
    def __init__(self, alpha=0.6):
        self.alpha = alpha
        self.prev_joints = None

    def update(self, current_joints):
        if self.prev_joints is None:
            self.prev_joints = current_joints
            return current_joints
        
        smoothed = {}
        for k, v in current_joints.items():
            # v and prev are numpy arrays
            smoothed[k] = self.alpha * v + (1 - self.alpha) * self.prev_joints[k]
            
        self.prev_joints = smoothed
        return smoothed

smoother = LandmarkSmoother(alpha=0.1) # Heavy smoothing for stable 3D

# --- Helper Functions ---
def compute_angle(p1, p2, p3):
    v1, v2 = p1 - p2, p3 - p2
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-8 or n2 < 1e-8: return 1.0
    return np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0)

def compute_unit_vector(p1, p2):
    v = p2 - p1
    n = np.linalg.norm(v)
    return v / n if n > 1e-8 else np.zeros(3)

def compute_distance(p1, p2):
    return np.linalg.norm(p2 - p1)

def extract_features(joints, angles_history):
    ls, rs = joints['L_Shoulder'], joints['R_Shoulder']
    le, re = joints['L_Elbow'], joints['R_Elbow']
    lw, rw = joints['L_Wrist'], joints['R_Wrist']
    
    features = []
    
    # 1. Angles
    l_elbow_angle = compute_angle(ls, le, lw)
    r_elbow_angle = compute_angle(rs, re, rw)
    features.extend([l_elbow_angle, r_elbow_angle])
    
    shoulder_center = (ls + rs) / 2
    l_shoulder_angle = compute_angle(shoulder_center, ls, le)
    r_shoulder_angle = compute_angle(shoulder_center, rs, re)
    features.extend([l_shoulder_angle, r_shoulder_angle])
    
    # 2. Unit Vectors
    for p1, p2 in [(ls, le), (rs, re), (le, lw), (re, rw), (ls, rs)]:
        features.extend(compute_unit_vector(p1, p2).tolist())
        
    # 3. Aux
    shoulder_width = np.linalg.norm(rs - ls)
    features.append(shoulder_width)
    
    l_wrist_rel_y = (lw[1] - ls[1]) / (shoulder_width + 1e-8)
    r_wrist_rel_y = (rw[1] - rs[1]) / (shoulder_width + 1e-8)
    features.extend([l_wrist_rel_y, r_wrist_rel_y])
    
    l_elbow_rel_y = (le[1] - ls[1]) / (shoulder_width + 1e-8)
    r_elbow_rel_y = (re[1] - rs[1]) / (shoulder_width + 1e-8)
    features.extend([l_elbow_rel_y, r_elbow_rel_y])
    
    features.append(l_elbow_angle - r_elbow_angle)
    
    # 4. Bicep Specific
    l_curl_ratio = (1.0 - l_elbow_angle) / 2.0
    r_curl_ratio = (1.0 - r_elbow_angle) / 2.0
    features.extend([l_curl_ratio, r_curl_ratio])
    
    l_wrist_height = (ls[1] - lw[1]) / (shoulder_width + 1e-8)
    r_wrist_height = (rs[1] - rw[1]) / (shoulder_width + 1e-8)
    features.extend([l_wrist_height, r_wrist_height])
    
    vertical = np.array([0, 1, 0])
    l_forearm_vert = np.dot(compute_unit_vector(le, lw), vertical)
    r_forearm_vert = np.dot(compute_unit_vector(re, rw), vertical)
    features.extend([l_forearm_vert, r_forearm_vert])
    
    l_arm_extend = compute_distance(ls, lw) / (shoulder_width + 1e-8)
    r_arm_extend = compute_distance(rs, rw) / (shoulder_width + 1e-8)
    features.extend([l_arm_extend, r_arm_extend])
    
    # 5. Motion (Vel/Acc)
    angles = np.array([l_elbow_angle, r_elbow_angle, l_shoulder_angle, r_shoulder_angle])
    
    if len(angles_history) >= 1:
        vel = angles - angles_history[-1]
    else:
        vel = np.zeros(4)
        
    if len(angles_history) >= 2:
        prev_vel = angles_history[-1] - angles_history[-2]
        acc = vel - prev_vel
    else:
        acc = np.zeros(4)
        
    magnitude = np.abs(vel).sum()
    elbow_vel = vel[:2]
    elbow_acc_mag = np.abs(acc[:2]).sum()
    
    features.extend(vel.tolist())
    features.extend(acc.tolist())
    features.append(magnitude)
    features.extend(elbow_vel.tolist())
    features.append(elbow_acc_mag)
    
    return np.array(features, dtype=np.float32), angles

def robust_normalize(emg):
    non_zero = emg[emg > 0.01]
    if len(non_zero) == 0: return np.zeros_like(emg)
    
    # Use 90th percentile to ignore outliers like 4095 spikes
    max_val = np.percentile(non_zero, 90) 
    if max_val < 10: max_val = np.percentile(emg, 99)
    if max_val < 1e-8: return np.zeros_like(emg)
    
    print(f"Normalizing with max_val: {max_val}")
    return np.clip(emg / max_val, 0, 1)

def main():
    if not os.path.exists(CSV_PATH):
        print(f"CSV File NOT found at {CSV_PATH}!")
        return
    if not os.path.exists(MP4_PATH):
        print(f"Video File NOT found at {MP4_PATH}!")
        return

    # 1. Load CSV EMG Data
    print(f"Loading CSV from {CSV_PATH}...")
    df = pd.read_csv(CSV_PATH)
    
    # emg_1 is usually the Bicep signal based on user logs
    emg_raw = df['emg_1'].values 
    csv_timestamps = df['timestamp'].values
    
    # Normalize EMG
    emg_norm_full = robust_normalize(emg_raw)
    
    # 2. Process Video
    print(f"Processing Video from {MP4_PATH}...")
    cap = cv2.VideoCapture(MP4_PATH)
    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0: fps = 30.0
    
    frames_features = []
    angles_history = []
    synced_emg = []
    
    frame_idx = 0
    start_time = csv_timestamps[0] if len(csv_timestamps) > 0 else 0.0
    
    while True:
        ret, frame = cap.read()
        if not ret: break
        
        # Calculate current frame timestamp
        current_time = (frame_idx / fps)
        
        # Find closest EMG sample
        # We assume recording started roughly at the same time, but CSV has its own timestamps.
        # Ideally, we find the row in CSV where timestamp is closest to current_time.
        # Note: CSV timestamps might be relative to script start or epoch.
        # Looking at user's CSV, it starts at 0.08s, so it seems relative to recording start.
        # We can use np.interp for smooth sampling or nearest neighbor.
        
        # Nearest neighbor
        closest_idx = (np.abs(csv_timestamps - current_time)).argmin()
        current_emg_val = emg_norm_full[closest_idx]
        synced_emg.append(current_emg_val)
        
        # Video Processing
        frame = cv2.flip(frame, 1) # Mirror to match recording
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        results = pose.process(rgb)
        
        if results.pose_world_landmarks:
            wlm = results.pose_world_landmarks.landmark
            # Mapping: MP indices -> Joints
            # Important: Mirroring logic from realtime_bicep_3d.py
            # SWAP_LEFT_RIGHT = True there (default).
            
            # SCALING FIX: Multiply by 1.0 to keep meters, but check shoulder width in extract_features
            # If the model expects larger values, we might need to scale.
            # But extract_features uses RELATIVE values (ratios), so absolute scale shouldn't matter much
            # UNLESS the angles are computed incorrectly due to small values.
            # Let's try to verify if values are too small -> No, they are float.
            
            joints = {
                'L_Shoulder': np.array([wlm[MP_R_SHOULDER].x, wlm[MP_R_SHOULDER].y, wlm[MP_R_SHOULDER].z]),
                'R_Shoulder': np.array([wlm[MP_L_SHOULDER].x, wlm[MP_L_SHOULDER].y, wlm[MP_L_SHOULDER].z]),
                'L_Elbow': np.array([wlm[MP_R_ELBOW].x, wlm[MP_R_ELBOW].y, wlm[MP_R_ELBOW].z]),
                'R_Elbow': np.array([wlm[MP_L_ELBOW].x, wlm[MP_L_ELBOW].y, wlm[MP_L_ELBOW].z]),
                'L_Wrist': np.array([wlm[MP_R_WRIST].x, wlm[MP_R_WRIST].y, wlm[MP_R_WRIST].z]),
                'R_Wrist': np.array([wlm[MP_L_WRIST].x, wlm[MP_L_WRIST].y, wlm[MP_L_WRIST].z]),
            }
            
            # Apply Smoothing
            joints = smoother.update(joints)
            
            feat, ang = extract_features(joints, angles_history)
            frames_features.append(feat)
            angles_history.append(ang)
        else:
            # Padding if detection fails
            if frames_features:
                frames_features.append(frames_features[-1])
            else:
                frames_features.append(np.zeros(45))
                
            if angles_history:
                angles_history.append(angles_history[-1])
            else:
                angles_history.append(np.zeros(4))
                
        frame_idx += 1

    cap.release()
    
    # Convert to numpy
    X_all = np.array(frames_features)
    y_all = np.array(synced_emg)
    
    # Determine Active Arm
    # Feature indices: 0=L_Elbow_Angle, 1=R_Elbow_Angle
    l_var = np.var(X_all[:, 0])
    r_var = np.var(X_all[:, 1])
    
    print(f"Variance - L: {l_var:.4f}, R: {r_var:.4f}")
    
    # Create 2-channel targets
    y_final = np.zeros((len(y_all), 2))
    if l_var > r_var:
        print("Detected LEFT arm motion.")
        y_final[:, 0] = y_all
    else:
        print("Detected RIGHT arm motion.")
        y_final[:, 1] = y_all
        
    # Create Sliding Window Sequences
    sequences = []
    targets = []
    
    for i in range(len(X_all) - SEQ_LEN):
        seq_x = X_all[i:i+SEQ_LEN]
        seq_y = y_final[i:i+SEQ_LEN]
        sequences.append(seq_x)
        targets.append(seq_y)
        
    X_out = np.array(sequences)
    y_out = np.array(targets)
    
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    x_path = os.path.join(SAVE_DIR, f'X_calibration_{timestamp}.npy')
    y_path = os.path.join(SAVE_DIR, f'y_calibration_{timestamp}.npy')
    
    np.save(x_path, X_out)
    np.save(y_path, y_out)
    
    print(f"SUCCESS! Saved {len(sequences)} sequences to {SAVE_DIR}")
    print(f"X: {X_out.shape}, y: {y_out.shape}")

if __name__ == "__main__":
    main()
