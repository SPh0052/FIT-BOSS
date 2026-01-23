import serial
import json
import time
import matplotlib.pyplot as plt
from collections import deque

ser = serial.Serial('COM9', 9600, timeout=1)
print("[INFO] Serial Open:", ser.name)

filename = f"emg_stream_{int(time.time())}.jsonl"
print(f"[INFO] 저장 파일: {filename}")

buffer = deque(maxlen=200)

plt.ion()
fig, ax = plt.subplots()

with open(filename, 'a') as f:
    try:
        while True:
            line = ser.readline().decode(errors='ignore').strip()
            if line:
                try:
                    data = json.loads(line)
                    emg = data.get("emg", 0)
                    
                    # 파일 저장 (실시간)
                    f.write(json.dumps(data) + '\n')
                    f.flush()
                    
                    # 시각화
                    buffer.append(emg)
                    ax.clear()
                    ax.plot(buffer)
                    ax.set_ylim(0, 4095)
                    ax.set_title(f"EMG: {emg} | ts: {data.get('ts', 0)}")
                    plt.pause(0.001)
                    
                except json.JSONDecodeError:
                    continue
                    
    except KeyboardInterrupt:
        print(f"\n[INFO] 종료! 파일 저장됨: {filename}")

    finally:
        ser.close()
