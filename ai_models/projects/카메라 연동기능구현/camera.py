import cv2
import mediapipe as mp
import socket
import json
import numpy as np
import matplotlib.pyplot as plt
from collections import deque

# 각도 계산 함수
def calculate_angle(a, b, c):
    a, b, c = np.array(a), np.array(b), np.array(c)
    ba = a - b
    bc = c - b
    cosine = np.dot(ba, bc) / (np.linalg.norm(ba) * np.linalg.norm(bc) + 1e-6)
    angle = np.arccos(np.clip(cosine, -1.0, 1.0))
    return np.degrees(angle)

# 1. 미디어파이프 및 카메라 초기화
mp_pose = mp.solutions.pose
pose = mp_pose.Pose(static_image_mode=False, model_complexity=1, min_detection_confidence=0.5)
cap = cv2.VideoCapture(0) # <--- cap 변수 선언 (노란 줄 해결)

# 2. UDP 소켓 설정
UDP_IP = "192.168.167.181" # WSL2 IP
UDP_PORT = 5005
sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
sock.setblocking(False) # 비차단 모드: 데이터가 없어도 프로그램이 멈추지 않음

# 3. 그래프 설정 (2행 1열)
plt.ion()
fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 8))

angle_history = deque(maxlen=100)
line1, = ax1.plot([], [], 'b-', label='Elbow Angle')
ax1.set_ylim(0, 180)
ax1.set_title('Real-time Joint Angle')
ax1.legend(loc='upper right')

emg_history = deque(maxlen=100)
line2, = ax2.plot([], [], 'r-', label='Bicep EMG')
ax2.set_ylim(0, 100) # MIA 수치가 40대이므로 100이 적당
ax2.set_title('Predicted Muscle Activity (MIA)')
ax2.legend(loc='upper right')

while cap.isOpened():
    ret, frame = cap.read()
    if not ret: break

    # [수정] 프레임의 높이(h)와 너비(w) 정의
    h, w, _ = frame.shape

    img_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    results = pose.process(img_rgb)

    if results.pose_landmarks:
        # [수정] 33개 전체 관절의 x, y 좌표를 하나의 리스트로 생성
        all_landmarks = []
        for lmk in results.pose_landmarks.landmark:
            all_landmarks.append([lmk.x, lmk.y]) # z는 제외하고 2D만

        # 시각화 및 각도 계산을 위한 특정 좌표 (기존 코드 활용)
        landmarks = results.pose_landmarks.landmark
        r_shoulder = [landmarks[12].x, landmarks[12].y]
        r_elbow = [landmarks[14].x, landmarks[14].y]
        r_wrist = [landmarks[16].x, landmarks[16].y]
        angle = calculate_angle(r_shoulder, r_elbow, r_wrist)

        # 픽셀 변환 및 시각화 (기존과 동일)
        shoulder_px = (int(r_shoulder[0] * w), int(r_shoulder[1] * h))
        elbow_px = (int(r_elbow[0] * w), int(r_elbow[1] * h))
        wrist_px = (int(r_wrist[0] * w), int(r_wrist[1] * h))
        
        cv2.line(frame, shoulder_px, elbow_px, (255, 0, 0), 4)
        cv2.line(frame, elbow_px, wrist_px, (0, 255, 0), 4)
        cv2.putText(frame, f"Angle: {angle:.1f}", (elbow_px[0]-50, elbow_px[1]-30), 
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 255), 2)

# [수정] 데이터 패키징 (33개 전체 데이터 전송)
        data = {
            "all_landmarks": all_landmarks,
            "elbow_angle": angle
        }
        sock.sendto(json.dumps(data).encode(), (UDP_IP, UDP_PORT))

    # 5. WSL2로부터 EMG 수치 수신 (핵심 추가)
    try:
        data_recv, _ = sock.recvfrom(1024)
        msg_recv = json.loads(data_recv.decode())
        emg_val = msg_recv.get("bicep_emg", 0)
        emg_history.append(emg_val)
    except BlockingIOError:
        pass # 아직 받은 데이터가 없으면 넘어감

    # 6. 그래프 실시간 업데이트
    angle_history.append(angle if 'angle' in locals() else 0)
    line1.set_data(range(len(angle_history)), list(angle_history))
    ax1.set_xlim(0, max(100, len(angle_history)))

    if len(emg_history) > 0:
        line2.set_data(range(len(emg_history)), list(emg_history))
        ax2.set_xlim(0, max(100, len(emg_history)))
        # 수치가 범위를 넘어가면 Y축 자동 조정
        if max(emg_history) > ax2.get_ylim()[1]:
            ax2.set_ylim(0, max(emg_history) * 1.2)

    fig.canvas.draw()
    fig.canvas.flush_events()

    cv2.imshow('MediaPipe + MIA Monitor', frame)
    if cv2.waitKey(1) & 0xFF == ord('q'): break

cap.release()
cv2.destroyAllWindows()
plt.close()