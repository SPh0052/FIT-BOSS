import numpy as np
import os
import matplotlib.pyplot as plt

DATA_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "personal_data")
emg_path = os.path.join(DATA_DIR, "user_emg.npy")

def check_stats():
    if not os.path.exists(emg_path):
        print(f"파일을 찾을 수 없습니다: {emg_path}")
        return

    emg = np.load(emg_path)
    print(f"데이터 개수: {len(emg)}")
    print(f"Min: {np.min(emg):.4f}")
    print(f"Max: {np.max(emg):.4f}")
    print(f"Mean: {np.mean(emg):.4f}")
    print(f"Median: {np.median(emg):.4f}")
    print(f"99th Percentile: {np.percentile(emg, 99):.4f}")
    
    # 0이 아닌 값들만 봤을 때
    non_zero = emg[emg > 0.01]
    if len(non_zero) > 0:
        print(f"Mean (active): {np.mean(non_zero):.4f}")
    
    # 정규화 시뮬레이션
    max_val = np.percentile(emg, 99)
    if max_val == 0: max_val = 1.0
    normalized = np.clip(emg / max_val, 0, 1)
    
    print("\n[Normalization Simulation]")
    print(f"Used Max Val (99%): {max_val:.4f}")
    print(f"Normalized Mean: {np.mean(normalized):.4f}")
    print(f"Normalized Max: {np.max(normalized):.4f}")
    
    # 히스토그램
    plt.figure(figsize=(10, 5))
    plt.subplot(1, 2, 1)
    plt.hist(emg, bins=50)
    plt.title("Raw EMG Distribution")
    
    plt.subplot(1, 2, 2)
    plt.plot(emg[:1000]) # 앞부분만
    plt.title("Raw EMG Signal (First 1000)")
    
    plt.tight_layout()
    plt.savefig("emg_stats.png")
    print("\n분포 그래프 저장됨: emg_stats.png")

if __name__ == "__main__":
    check_stats()
