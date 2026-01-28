import time
from collections import deque
import csv
from pathlib import Path

import numpy as np
import cv2
import mediapipe as mp
import torch

# MusclesInAction model
import musclesinaction.models.modelposetoemg as modelposetoemg

# --------- config ---------
CKPT_PATH = "pretrained-checkpoints/generalization_new_cond_clean_posetoemg/model_100.pth"
SEQ_LEN = 30
HIST_LEN = 150  # graph history length
CONDVAL = 1.0   # demo: 고정 condition (원래는 운동종류/조건값)
USE_DEPTH = False  # 빠른 데모는 False 권장 (True면 depth로 z를 보정할 수 있음)
# --------------------------

def pick_25_from_mediapipe(lm33):
    """
    MediaPipe Pose 33개 중 '대충 25개'를 뽑아 25x3으로 만드는 간단 매핑.
    모델이 어떤 25관절로 학습됐는지 정확 매핑은 논문/데이터 기준으로 맞추는 게 베스트지만,
    '빠르게 보기' 목적이면 아래 정도로도 일단 값은 나옴.
    """
    idx = [
        0,   # nose
        11, 12,  # shoulders
        13, 14,  # elbows
        15, 16,  # wrists
        23, 24,  # hips
        25, 26,  # knees
        27, 28,  # ankles
        31, 32,  # feet
        7, 8,    # ears
        5, 6,    # eyes outer
        1, 2,    # eyes inner
        9, 10,   # mouth
        19, 20,  # index finger (proxy)
        21       # thumb (proxy)
    ]
    # idx 길이가 25가 아니면 조정
    idx = idx[:25]
    out = []
    for i in idx:
        p = lm33[i]
        out.append([p.x, p.y, p.z])
    return np.array(out, dtype=np.float32)  # (25,3)

def draw_emg_overlay(frame, emg8):
    h, w = frame.shape[:2]
    x0, y0 = 20, 30
    for ch in range(8):
        txt = f"EMG{ch+1}: {emg8[ch]: .3f}"
        cv2.putText(frame, txt, (x0, y0 + ch*22),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0,255,0), 2, cv2.LINE_AA)

def draw_simple_graph(frame, hist8):
    """
    hist8: list of 8 deques, each len<=HIST_LEN
    OpenCV로 아주 단순한 라인 그래프 8개를 같은 박스에 겹쳐서 그림(빠른 데모용).
    """
    h, w = frame.shape[:2]
    gh, gw = 160, 360
    x1, y1 = w - gw - 20, 20
    x2, y2 = x1 + gw, y1 + gh
    cv2.rectangle(frame, (x1, y1), (x2, y2), (40,40,40), -1)
    cv2.rectangle(frame, (x1, y1), (x2, y2), (200,200,200), 1)

    # normalize by global min/max for stability
    all_vals = []
    for d in hist8:
        all_vals.extend(list(d))
    if len(all_vals) < 5:
        return
    vmin, vmax = np.percentile(all_vals, 5), np.percentile(all_vals, 95)
    if abs(vmax - vmin) < 1e-6:
        vmax = vmin + 1e-6

    # draw 8 lines
    for ch in range(8):
        vals = np.array(hist8[ch], dtype=np.float32)
        if len(vals) < 2:
            continue
        xs = np.linspace(x1, x2, len(vals)).astype(np.int32)
        ys = (y2 - (vals - vmin) / (vmax - vmin) * gh).astype(np.int32)
        pts = np.stack([xs, ys], axis=1)
        cv2.polylines(frame, [pts], False, (0, 255, 0), 1)

def main():
    device = "cuda" if torch.cuda.is_available() else "cpu"
    print("device:", device)

    ckpt = torch.load(CKPT_PATH, map_location="cpu")
    model_args = ckpt["model_args"]
    # device 문자열/세팅 보정
    model_args["device"] = device

    net = modelposetoemg.TransformerEnc(**model_args).to(device)
    net.load_state_dict(ckpt["my_model"])
    net.eval()

    # .csv 저장
    save_dir = Path("outputs")
    save_dir.mkdir(exist_ok=True)
    csv_path = save_dir / "pose_emg_realsense.csv"

    csv_f = open(csv_path, "w", newline="")
    csv_wr = csv.writer(csv_f)
    csv_wr.writerow(["t"] + [f"p{i}" for i in range(75)] + [f"emg{i+1}" for i in range(8)])


    # RealSense
    import pyrealsense2 as rs
    pipeline = rs.pipeline()
    config = rs.config()
    config.enable_stream(rs.stream.color, 640, 480, rs.format.bgr8, 30)
    if USE_DEPTH:
        config.enable_stream(rs.stream.depth, 640, 480, rs.format.z16, 30)
    ctx = rs.context()
    if len(ctx.query_devices()) == 0:
        raise RuntimeError("RealSense device not visible to Python. Close RealSense Viewer and fix SDK/DLL install.")

    pipeline.start(config)

    mp_pose = mp.solutions.pose
    pose = mp_pose.Pose(
        static_image_mode=False,
        model_complexity=1,
        enable_segmentation=False,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5,
    )

    seq = deque(maxlen=SEQ_LEN)
    hist8 = [deque(maxlen=HIST_LEN) for _ in range(8)]
    last_t = time.time()

    try:
        while True:
            frames = pipeline.wait_for_frames()
            color_frame = frames.get_color_frame()
            if not color_frame:
                continue
            frame = np.asanyarray(color_frame.get_data())

            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            res = pose.process(rgb)

            emg_now = None
            if res.pose_landmarks:
                lm = res.pose_landmarks.landmark
                j25 = pick_25_from_mediapipe(lm)   # (25,3)
                v75 = j25.reshape(-1)              # (75,)
                seq.append(v75)

                if len(seq) == SEQ_LEN:
                    x = np.stack(seq, axis=0)  # (30,75)
                    x = torch.from_numpy(x).unsqueeze(0).to(device)  # (1,30,75)
                    cond = torch.tensor([CONDVAL], device=device).float()

                    with torch.no_grad():
                        y = net(x, cond)  # (1,8,30)
                        emg_now = y[0, :, -1].detach().cpu().numpy()  # (8,)
                    t = time.time()
                    csv_wr.writerow([t] + v75.tolist() + emg_now.tolist())

                    for ch in range(8):
                        hist8[ch].append(float(emg_now[ch]))

                # draw pose landmarks (optional)
                mp.solutions.drawing_utils.draw_landmarks(
                    frame, res.pose_landmarks, mp_pose.POSE_CONNECTIONS
                )

            # FPS
            now = time.time()
            fps = 1.0 / max(1e-6, (now - last_t))
            last_t = now
            cv2.putText(frame, f"FPS: {fps: .1f}", (20, 470),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255,255,255), 2)

            if emg_now is not None:
                draw_emg_overlay(frame, emg_now)
                draw_simple_graph(frame, hist8)
            else:
                cv2.putText(frame, "Waiting pose / seq...", (20, 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0,0,255), 2)

            cv2.imshow("RealSense Pose + Predicted EMG(8ch)", frame)
            if cv2.waitKey(1) & 0xFF == 27:  # ESC
                break

    finally:
        pipeline.stop()
        cv2.destroyAllWindows()
        csv_f.close()
        print("CSV saved:", csv_path)


if __name__ == "__main__":
    main()
