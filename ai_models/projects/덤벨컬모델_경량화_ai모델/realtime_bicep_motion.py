"""
덤벨컬 이두박근 EMG 실시간 추론 (좌/우 분리 출력)

모델 출력:
- output[0] = 왼쪽 이두박근 EMG
- output[1] = 오른쪽 이두박근 EMG

실행: python realtime_bicep_motion.py
종료: 'q' 키
"""
import os
import cv2
import numpy as np
import torch
import torch.nn as nn
import mediapipe as mp
import requests
from collections import deque

DATA_DIR = os.path.dirname(os.path.abspath(__file__))
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')

SEQ_LEN = 30
TARGET_MUSCLE_NAME = "이두박근"
SPORTS_ID = 3
BACKEND_URL = "http://127.0.0.1:8000/api/v1/llm/exercise/muscle-activity"

# MediaPipe 인덱스 (원본)
MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
MP_L_ELBOW, MP_R_ELBOW = 13, 14
MP_L_WRIST, MP_R_WRIST = 15, 16
MP_L_HIP, MP_R_HIP = 23, 24

SKELETON = [
    ('L_Shoulder', 'R_Shoulder'), ('L_Shoulder', 'L_Elbow'), ('R_Shoulder', 'R_Elbow'),
    ('L_Elbow', 'L_Wrist'), ('R_Elbow', 'R_Wrist'), ('L_Shoulder', 'L_Hip'), ('R_Shoulder', 'R_Hip')
]


class SelfAttention(nn.Module):
    def __init__(self, hidden_dim, num_heads=4, dropout=0.1):
        super().__init__()
        self.attention = nn.MultiheadAttention(hidden_dim, num_heads, dropout=dropout, batch_first=True)
        self.norm = nn.LayerNorm(hidden_dim)
        self.dropout = nn.Dropout(dropout)

    def forward(self, x):
        attn_out, _ = self.attention(x, x, x)
        return self.norm(x + self.dropout(attn_out))


class BicepEMGModel(nn.Module):
    """
    좌우 완전 독립 출력 모델 (Decoupled Output)

    왼팔/오른팔 출력이 서로 영향을 주지 않도록
    각각 독립적인 출력 헤드 사용
    """
    def __init__(self, input_dim, output_dim, hidden_dim, num_heads, num_layers, dropout=0.2, seq_len=30):
        super().__init__()
        self.input_proj = nn.Sequential(
            nn.Linear(input_dim, hidden_dim), nn.LayerNorm(hidden_dim), nn.GELU(), nn.Dropout(dropout)
        )
        self.pos_embed = nn.Parameter(torch.randn(1, seq_len, hidden_dim) * 0.02)
        encoder_layer = nn.TransformerEncoderLayer(
            d_model=hidden_dim, nhead=num_heads, dim_feedforward=hidden_dim * 2,
            dropout=dropout, batch_first=True, activation='gelu'
        )
        self.encoder = nn.TransformerEncoder(encoder_layer, num_layers=num_layers)
        self.self_attention = SelfAttention(hidden_dim, num_heads, dropout)

        # 좌우 독립 출력 헤드
        self.left_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2), nn.GELU(), nn.Dropout(dropout),
            nn.Linear(hidden_dim // 2, hidden_dim // 4), nn.GELU(), nn.Dropout(dropout / 2),
            nn.Linear(hidden_dim // 4, 1)
        )
        self.right_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 2), nn.GELU(), nn.Dropout(dropout),
            nn.Linear(hidden_dim // 2, hidden_dim // 4), nn.GELU(), nn.Dropout(dropout / 2),
            nn.Linear(hidden_dim // 4, 1)
        )
        self.peak_head = nn.Sequential(
            nn.Linear(hidden_dim, hidden_dim // 4), nn.GELU(), nn.Linear(hidden_dim // 4, 1)
        )

    def forward(self, x, return_peak=False):
        x = self.input_proj(x) + self.pos_embed
        x = self.encoder(x)
        x = self.self_attention(x)
        # 좌우 독립 출력
        left_out = self.left_head(x)
        right_out = self.right_head(x)
        out = torch.cat([left_out, right_out], dim=-1)
        return (out, self.peak_head(x)) if return_peak else out


def compute_angle(p1, p2, p3):
    v1, v2 = p1 - p2, p3 - p2
    n1, n2 = np.linalg.norm(v1), np.linalg.norm(v2)
    if n1 < 1e-8 or n2 < 1e-8:
        return 1.0
    return np.clip(np.dot(v1, v2) / (n1 * n2), -1.0, 1.0)


def compute_unit_vector(p1, p2):
    v = p2 - p1
    n = np.linalg.norm(v)
    return v / n if n > 1e-8 else np.zeros(3)


def compute_distance(p1, p2):
    return np.linalg.norm(p2 - p1)


def extract_features(joints, prev=None, prev2=None, ref_pos=None):
    """
    60차원 피처 추출 (가슴 중앙 기준 상대 좌표 사용)

    학습 데이터와 동일한 좌표계를 사용하여 좌우 독립성 확보
    """
    ls, rs = joints['L_Shoulder'], joints['R_Shoulder']
    le, re = joints['L_Elbow'], joints['R_Elbow']
    lw, rw = joints['L_Wrist'], joints['R_Wrist']
    lh, rh = joints.get('L_Hip', np.zeros(3)), joints.get('R_Hip', np.zeros(3))

    # ========== 가슴 중앙점 기준 상대 좌표 ==========
    chest_center = (ls + rs) / 2
    ls_rel = ls - chest_center
    rs_rel = rs - chest_center
    le_rel = le - chest_center
    re_rel = re - chest_center
    lw_rel = lw - chest_center
    rw_rel = rw - chest_center

    features = []

    # 1. 관절 각도 (스케일 불변)
    l_ea = compute_angle(ls, le, lw)
    r_ea = compute_angle(rs, re, rw)
    features.extend([l_ea, r_ea])

    sc = chest_center
    features.extend([compute_angle(sc, ls, le), compute_angle(sc, rs, re)])

    # 2. 뼈 단위벡터 (방향만)
    for p1, p2 in [(ls, le), (rs, re), (le, lw), (re, rw), (ls, rs)]:
        features.extend(compute_unit_vector(p1, p2).tolist())

    # 3. 보조 (상대 좌표 기반)
    sw = np.linalg.norm(rs - ls)
    features.extend([sw, lw_rel[1] - rw_rel[1], le_rel[1] - re_rel[1]])

    # 4. Bicep 특화 (좌우 독립)
    l_curl = (1.0 - l_ea) / 2.0
    r_curl = (1.0 - r_ea) / 2.0
    features.extend([l_curl, r_curl])

    l_wh = ls_rel[1] - lw_rel[1]
    r_wh = rs_rel[1] - rw_rel[1]
    features.extend([l_wh, r_wh])

    vert = np.array([0, 1, 0])
    features.extend([np.dot(compute_unit_vector(le, lw), vert), np.dot(compute_unit_vector(re, rw), vert)])

    # 손목-어깨 오프셋 (상대 좌표 기반)
    features.extend((lw_rel - ls_rel).tolist())
    features.extend((rw_rel - rs_rel).tolist())
    features.append((l_curl + r_curl) / 2.0)
    features.extend([l_curl - r_curl, l_wh - r_wh])

    # 5. 거리 기반
    l_dist, r_dist = compute_distance(ls, lw), compute_distance(rs, rw)
    features.extend([l_dist / sw if sw > 0.01 else l_dist, r_dist / sw if sw > 0.01 else r_dist])

    if prev:
        pl_dist = compute_distance(prev['L_Shoulder'], prev['L_Wrist'])
        pr_dist = compute_distance(prev['R_Shoulder'], prev['R_Wrist'])
        l_dv, r_dv = l_dist - pl_dist, r_dist - pr_dist
    else:
        l_dv = r_dv = pl_dist = pr_dist = 0

    features.extend([l_dv, r_dv])

    if prev and prev2:
        ppl = compute_distance(prev2['L_Shoulder'], prev2['L_Wrist'])
        ppr = compute_distance(prev2['R_Shoulder'], prev2['R_Wrist'])
        features.extend([l_dv - (pl_dist - ppl), r_dv - (pr_dist - ppr)])
    else:
        features.extend([0.0, 0.0])

    if ref_pos is not None:
        features.extend([np.linalg.norm(ls - ref_pos[0]), np.linalg.norm(rs - ref_pos[1])])
    else:
        features.extend([0.0, 0.0])

    hc = (lh + rh) / 2
    features.extend([np.linalg.norm(sc[:2] - hc[:2]), abs(lh[2] - rh[2])])

    return np.array(features, dtype=np.float32)


def extract_angles(joints):
    ls, rs = joints['L_Shoulder'], joints['R_Shoulder']
    le, re = joints['L_Elbow'], joints['R_Elbow']
    lw, rw = joints['L_Wrist'], joints['R_Wrist']
    sc = (ls + rs) / 2
    return np.array([
        compute_angle(ls, le, lw), compute_angle(rs, re, rw),
        compute_angle(sc, ls, le), compute_angle(sc, rs, re)
    ], dtype=np.float32)


def send_to_backend(user_id, emg_value):
    try:
        r = requests.post(BACKEND_URL, json={"user_id": user_id, "sports_id": SPORTS_ID, "muscle_activity": emg_value}, timeout=5)
        return r.json()
    except Exception as e:
        return {"success": False, "message": str(e)}


def create_dual_bar_graph(l_emg, r_emg, stability, width=250, height=350):
    """좌/우 이두박근 EMG 막대 그래프"""
    canvas = np.zeros((height, width, 3), dtype=np.uint8)
    canvas[:] = (40, 40, 40)

    bar_h = height - 140
    bar_w = 60
    margin = 30
    gap = 30

    # 좌측 바 (화면 왼쪽 = 해부학적 왼쪽)
    l_bar_x = 40
    l_fill_h = int(min(l_emg / 100, 1.0) * bar_h)
    l_bar_top = margin + bar_h - l_fill_h

    cv2.rectangle(canvas, (l_bar_x, margin), (l_bar_x + bar_w, margin + bar_h), (80, 80, 80), 2)
    if l_fill_h > 0:
        color = (255, 100, 100)  # BGR: 빨강 (왼쪽)
        cv2.rectangle(canvas, (l_bar_x, l_bar_top), (l_bar_x + bar_w, margin + bar_h), color, -1)

    # 우측 바 (화면 오른쪽 = 해부학적 오른쪽)
    r_bar_x = l_bar_x + bar_w + gap
    r_fill_h = int(min(r_emg / 100, 1.0) * bar_h)
    r_bar_top = margin + bar_h - r_fill_h

    cv2.rectangle(canvas, (r_bar_x, margin), (r_bar_x + bar_w, margin + bar_h), (80, 80, 80), 2)
    if r_fill_h > 0:
        color = (100, 100, 255)  # BGR: 파랑 (오른쪽)
        cv2.rectangle(canvas, (r_bar_x, r_bar_top), (r_bar_x + bar_w, margin + bar_h), color, -1)

    # 눈금
    for pct in [25, 50, 75, 100]:
        y = margin + bar_h - int(pct / 100 * bar_h)
        cv2.line(canvas, (l_bar_x - 5, y), (l_bar_x, y), (120, 120, 120), 1)
        cv2.putText(canvas, str(pct), (l_bar_x - 30, y + 5), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (150, 150, 150), 1)

    # 레이블
    cv2.putText(canvas, 'L', (l_bar_x + 22, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 100, 100), 2)
    cv2.putText(canvas, 'R', (r_bar_x + 22, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (100, 100, 255), 2)

    # 값 표시
    cv2.putText(canvas, str(l_emg), (l_bar_x + 15, max(l_bar_top - 10, margin + 15)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.putText(canvas, str(r_emg), (r_bar_x + 15, max(r_bar_top - 10, margin + 15)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

    # 평균
    avg_emg = (l_emg + r_emg) // 2
    cv2.putText(canvas, f'Avg: {avg_emg}', (width // 2 - 30, margin + bar_h + 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (100, 255, 100), 2)

    # 안정성
    sy = height - 60
    cv2.putText(canvas, 'Stability', (width // 2 - 35, sy), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (200, 200, 200), 1)
    sb_w = 100
    sb_x = width // 2 - 50
    sb_fill = int(sb_w * min(stability, 1.0))
    cv2.rectangle(canvas, (sb_x, sy + 10), (sb_x + sb_w, sy + 30), (80, 80, 80), 2)
    if sb_fill > 0:
        sc = (100, 255, 100) if stability > 0.7 else (100, 200, 255) if stability > 0.4 else (100, 100, 255)
        cv2.rectangle(canvas, (sb_x, sy + 10), (sb_x + sb_fill, sy + 30), sc, -1)
    cv2.putText(canvas, f'{int(stability * 100)}%', (sb_x + sb_w + 5, sy + 25),
                cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)

    return canvas


# 메인
print(f"Device: {DEVICE}")
print("모델 로딩...")

ckpt_path = os.path.join(DATA_DIR, 'best_bicep_motion.pth')
if not os.path.exists(ckpt_path):
    ckpt_path = os.path.join(DATA_DIR, 'final_bicep_motion.pth')
if not os.path.exists(ckpt_path):
    print("모델 없음! 먼저 학습하세요.")
    exit(1)

ckpt = torch.load(ckpt_path, map_location=DEVICE, weights_only=False)
uses_logits = ckpt.get('uses_logits', False)
output_dim = ckpt.get('output_dim', 1)
print(f"체크포인트: {os.path.basename(ckpt_path)}, 입력: {ckpt['input_dim']}, 출력: {output_dim}, Logits: {uses_logits}")

model = BicepEMGModel(
    ckpt['input_dim'], ckpt['output_dim'], ckpt['hidden_dim'],
    ckpt['num_heads'], ckpt['num_layers'], seq_len=SEQ_LEN
).to(DEVICE)
model.load_state_dict(ckpt['model_state_dict'])
model.eval()

mp_pose = mp.solutions.pose
pose = mp_pose.Pose(static_image_mode=False, model_complexity=1, smooth_landmarks=True,
                    min_detection_confidence=0.5, min_tracking_confidence=0.5)

feature_buffer = deque(maxlen=SEQ_LEN)
angles_history = deque(maxlen=3)
joints_history = deque(maxlen=3)
ref_shoulder_buffer = deque(maxlen=30)

# ========== 기준선 보정 설정 ==========
CALIBRATION_FRAMES = 60  # 약 2초 (30fps 기준)
calibration_buffer = deque(maxlen=CALIBRATION_FRAMES)
baseline_left = 0.0
baseline_right = 0.0
is_calibrating = False
calibration_done = False

cap = cv2.VideoCapture(0)
if not cap.isOpened():
    print("웹캠 열기 실패")
    exit(1)

cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)

left_emg = 0
right_emg = 0
left_emg_raw = 0.0
right_emg_raw = 0.0
elbow_l = elbow_r = 180.0
stability = 1.0
ref_pos = None
USER_ID = 1

print(f"타겟: {TARGET_MUSCLE_NAME}, sports_id: {SPORTS_ID}")
print(f"출력 채널: {output_dim} (left, right)" if output_dim == 2 else f"출력 채널: {output_dim}")
print("실행 중... 'q':종료, 's':저장, 'r':리셋, 'c':기준선 보정, 'd':디버그 토글, 'l':CSV 로깅")

# 디버그 모드
DEBUG_MODE = False
debug_frame_count = 0

# CSV 로깅
import csv
from datetime import datetime
CSV_LOG_FILE = None
CSV_WRITER = None
CSV_LOGGING = False

while True:
    ret, frame = cap.read()
    if not ret:
        break

    frame = cv2.flip(frame, 1)
    results = pose.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

    if results.pose_landmarks:
        lm = results.pose_landmarks.landmark

        # 미러링 보정: 화면 flip 후 MediaPipe L/R 스왑
        # 화면 왼쪽 = 사용자 해부학적 왼쪽이 되도록 좌우 교환
        joints = {
            'L_Shoulder': np.array([lm[MP_R_SHOULDER].x, lm[MP_R_SHOULDER].y, lm[MP_R_SHOULDER].z]),
            'R_Shoulder': np.array([lm[MP_L_SHOULDER].x, lm[MP_L_SHOULDER].y, lm[MP_L_SHOULDER].z]),
            'L_Elbow': np.array([lm[MP_R_ELBOW].x, lm[MP_R_ELBOW].y, lm[MP_R_ELBOW].z]),
            'R_Elbow': np.array([lm[MP_L_ELBOW].x, lm[MP_L_ELBOW].y, lm[MP_L_ELBOW].z]),
            'L_Wrist': np.array([lm[MP_R_WRIST].x, lm[MP_R_WRIST].y, lm[MP_R_WRIST].z]),
            'R_Wrist': np.array([lm[MP_L_WRIST].x, lm[MP_L_WRIST].y, lm[MP_L_WRIST].z]),
            'L_Hip': np.array([lm[MP_R_HIP].x, lm[MP_R_HIP].y, lm[MP_R_HIP].z]),
            'R_Hip': np.array([lm[MP_L_HIP].x, lm[MP_L_HIP].y, lm[MP_L_HIP].z]),
        }

        ref_shoulder_buffer.append([joints['L_Shoulder'].copy(), joints['R_Shoulder'].copy()])
        if len(ref_shoulder_buffer) >= 10 and ref_pos is None:
            arr = np.array(list(ref_shoulder_buffer))
            ref_pos = np.array([arr[:, 0].mean(0), arr[:, 1].mean(0)])

        # 가슴 중앙점 계산 (상대 좌표 기준점)
        chest_center = (joints['L_Shoulder'] + joints['R_Shoulder']) / 2

        # 상대 좌표 계산 (디버그/로깅용)
        ls_rel = joints['L_Shoulder'] - chest_center
        rs_rel = joints['R_Shoulder'] - chest_center
        le_rel = joints['L_Elbow'] - chest_center
        re_rel = joints['R_Elbow'] - chest_center
        lw_rel = joints['L_Wrist'] - chest_center
        rw_rel = joints['R_Wrist'] - chest_center

        # 컬 비율 계산
        cos_l = compute_angle(joints['L_Shoulder'], joints['L_Elbow'], joints['L_Wrist'])
        cos_r = compute_angle(joints['R_Shoulder'], joints['R_Elbow'], joints['R_Wrist'])
        l_curl_ratio = (1.0 - cos_l) / 2.0
        r_curl_ratio = (1.0 - cos_r) / 2.0

        # 디버그 출력 (10프레임마다)
        if DEBUG_MODE:
            debug_frame_count += 1
            if debug_frame_count % 10 == 0:
                print(f"\n[DEBUG] Frame {debug_frame_count}")
                print(f"  Chest Center: x={chest_center[0]:.3f}, y={chest_center[1]:.3f}")
                print(f"  === 절대 좌표 ===")
                print(f"  L_Shoulder: x={joints['L_Shoulder'][0]:.3f}, y={joints['L_Shoulder'][1]:.3f}")
                print(f"  R_Shoulder: x={joints['R_Shoulder'][0]:.3f}, y={joints['R_Shoulder'][1]:.3f}")
                print(f"  L_Wrist:    x={joints['L_Wrist'][0]:.3f}, y={joints['L_Wrist'][1]:.3f}")
                print(f"  R_Wrist:    x={joints['R_Wrist'][0]:.3f}, y={joints['R_Wrist'][1]:.3f}")
                print(f"  === 상대 좌표 (가슴 중앙 기준) ===")
                print(f"  L_Wrist_rel: x={lw_rel[0]:.3f}, y={lw_rel[1]:.3f}")
                print(f"  R_Wrist_rel: x={rw_rel[0]:.3f}, y={rw_rel[1]:.3f}")
                print(f"  === 컬 비율 ===")
                print(f"  L_Curl: {l_curl_ratio:.3f}, R_Curl: {r_curl_ratio:.3f}, Diff: {l_curl_ratio - r_curl_ratio:.3f}")

        # CSV 로깅
        if CSV_LOGGING and CSV_WRITER:
            CSV_WRITER.writerow([
                debug_frame_count,
                joints['L_Shoulder'][0], joints['L_Shoulder'][1],
                joints['R_Shoulder'][0], joints['R_Shoulder'][1],
                joints['L_Elbow'][0], joints['L_Elbow'][1],
                joints['R_Elbow'][0], joints['R_Elbow'][1],
                joints['L_Wrist'][0], joints['L_Wrist'][1],
                joints['R_Wrist'][0], joints['R_Wrist'][1],
                lw_rel[0], lw_rel[1], rw_rel[0], rw_rel[1],
                l_curl_ratio, r_curl_ratio, l_curl_ratio - r_curl_ratio,
                left_emg, right_emg
            ])

        # 팔꿈치 각도 (도 단위)
        cos_l = compute_angle(joints['L_Shoulder'], joints['L_Elbow'], joints['L_Wrist'])
        cos_r = compute_angle(joints['R_Shoulder'], joints['R_Elbow'], joints['R_Wrist'])
        elbow_l = np.degrees(np.arccos(np.clip(cos_l, -1, 1)))
        elbow_r = np.degrees(np.arccos(np.clip(cos_r, -1, 1)))

        prev = joints_history[-1] if len(joints_history) >= 1 else None
        prev2 = joints_history[-2] if len(joints_history) >= 2 else None

        base = extract_features(joints, prev, prev2, ref_pos)

        # 안정성
        if ref_pos is not None:
            ls_diff = np.linalg.norm(joints['L_Shoulder'] - ref_pos[0])
            rs_diff = np.linalg.norm(joints['R_Shoulder'] - ref_pos[1])
            stability = max(0, 1 - (ls_diff + rs_diff) * 5)

        angles = extract_angles(joints)
        angles_history.append(angles)
        joints_history.append(joints.copy())

        vel = angles_history[-1] - angles_history[-2] if len(angles_history) >= 2 else np.zeros(4, dtype=np.float32)
        acc = vel - (angles_history[-2] - angles_history[-3]) if len(angles_history) >= 3 else np.zeros(4, dtype=np.float32)

        motion_mag = np.array([np.abs(vel).sum()], dtype=np.float32)
        extra = np.array([abs(vel[0]) + abs(vel[1]), base[40] + base[41] if len(base) > 41 else 0, motion_mag[0] / 4.0], dtype=np.float32)

        full = np.concatenate([base, vel, acc, motion_mag, vel[:2], acc[:2], extra])
        feature_buffer.append(full)

        if len(feature_buffer) >= SEQ_LEN:
            seq = np.array(list(feature_buffer))[-SEQ_LEN:]
            with torch.no_grad():
                pred = model(torch.tensor(seq, dtype=torch.float32).unsqueeze(0).to(DEVICE))
                if uses_logits:
                    pred = torch.sigmoid(pred)

                if output_dim == 2:
                    # 2채널 출력: [left, right]
                    left_emg_raw = float(pred[0, -1, 0].cpu())
                    right_emg_raw = float(pred[0, -1, 1].cpu())

                    # 기준선 보정 적용
                    if calibration_done:
                        left_adj = left_emg_raw - baseline_left
                        right_adj = right_emg_raw - baseline_right
                        # 보정된 값이 음수가 되지 않도록
                        left_adj = max(0, left_adj)
                        right_adj = max(0, right_adj)
                    else:
                        left_adj = left_emg_raw
                        right_adj = right_emg_raw

                    left_emg = int(round(left_adj * 100))
                    right_emg = int(round(right_adj * 100))

                    # 디버그: 모델 출력 확인
                    if DEBUG_MODE and debug_frame_count % 10 == 0:
                        print(f"  [Model] Raw: L={left_emg_raw:.3f}, R={right_emg_raw:.3f}")
                        print(f"  [Model] Adj: L={left_emg}, R={right_emg}")

                    # 보정 중일 때 버퍼에 추가
                    if is_calibrating:
                        calibration_buffer.append((left_emg_raw, right_emg_raw))
                        if len(calibration_buffer) >= CALIBRATION_FRAMES:
                            # 보정 완료 - 평균 계산
                            arr = np.array(list(calibration_buffer))
                            baseline_left = np.mean(arr[:, 0])
                            baseline_right = np.mean(arr[:, 1])
                            is_calibrating = False
                            calibration_done = True
                            print(f"[보정 완료] L baseline: {baseline_left:.4f}, R baseline: {baseline_right:.4f}")
                else:
                    # 1채널 출력 (구버전 호환)
                    total_emg = float(pred[0, -1, 0].cpu()) * 100
                    l_curl = max(0, (180 - elbow_l) / 180)
                    r_curl = max(0, (180 - elbow_r) / 180)
                    total_curl = l_curl + r_curl + 0.001
                    left_emg = int(round(total_emg * (l_curl / total_curl)))
                    right_emg = int(round(total_emg * (r_curl / total_curl)))

        # 스켈레톤
        h, w = frame.shape[:2]
        for j1, j2 in SKELETON:
            if j1 in joints and j2 in joints:
                pt1 = (int(joints[j1][0] * w), int(joints[j1][1] * h))
                pt2 = (int(joints[j2][0] * w), int(joints[j2][1] * h))
                cv2.line(frame, pt1, pt2, (255, 255, 0), 2)

        for name, pos in joints.items():
            cv2.circle(frame, (int(pos[0] * w), int(pos[1] * h)), 5, (0, 255, 0), -1)

        # 각도 표시 (화면 기준 위치)
        lep = (int(joints['L_Elbow'][0] * w), int(joints['L_Elbow'][1] * h))
        rep = (int(joints['R_Elbow'][0] * w), int(joints['R_Elbow'][1] * h))
        cv2.putText(frame, f'{elbow_l:.0f}', (lep[0] - 30, lep[1] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 100, 100), 2)
        cv2.putText(frame, f'{elbow_r:.0f}', (rep[0] + 10, rep[1] - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (100, 100, 255), 2)

    # 레이아웃
    cam_small = cv2.resize(frame, (400, 350))
    graph = create_dual_bar_graph(left_emg, right_emg, stability)

    title = np.zeros((60, 250, 3), dtype=np.uint8)
    title[:] = (30, 30, 30)
    cv2.putText(title, 'Dumbbell Curl', (60, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.putText(title, f'L:{elbow_l:.0f} R:{elbow_r:.0f}', (75, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.45, (0, 255, 255), 1)

    graph_full = np.vstack([title, graph])
    gh, gw = graph_full.shape[:2]
    ch, cw = cam_small.shape[:2]

    canvas = np.zeros((max(gh, ch), cw + gw, 3), dtype=np.uint8)
    canvas[:ch, :cw] = cam_small
    canvas[:gh, cw:] = graph_full

    cv2.putText(canvas, f'Buffer: {len(feature_buffer)}/{SEQ_LEN}', (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
    cv2.putText(canvas, f'L Bicep: {left_emg}  R Bicep: {right_emg}', (10, 50), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 0), 2)

    # 보정 상태 표시
    if is_calibrating:
        progress = len(calibration_buffer) / CALIBRATION_FRAMES * 100
        cv2.putText(canvas, f'CALIBRATING... {progress:.0f}%', (10, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2)
    elif calibration_done:
        cv2.putText(canvas, f'[Cal] L:{baseline_left:.2f} R:{baseline_right:.2f}', (10, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (100, 255, 100), 1)
    else:
        cv2.putText(canvas, "'c':calibrate (stand still)", (10, 75), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)

    cv2.putText(canvas, "'s':save 'r':reset 'd':debug 'l':log 'q':quit", (10, 95), cv2.FONT_HERSHEY_SIMPLEX, 0.4, (200, 200, 200), 1)

    cv2.imshow('Dumbbell Curl EMG - L/R', canvas)

    key = cv2.waitKey(1) & 0xFF
    if key == ord('q'):
        break
    elif key == ord('s'):
        avg_emg = (left_emg + right_emg) // 2
        result = send_to_backend(USER_ID, avg_emg)
        print(f"[저장] L:{left_emg} R:{right_emg} Avg:{avg_emg} → {result}")
    elif key == ord('r'):
        ref_pos = None
        ref_shoulder_buffer.clear()
        baseline_left = 0.0
        baseline_right = 0.0
        calibration_done = False
        is_calibrating = False
        calibration_buffer.clear()
        print("[리셋] 자세 + 보정 초기화")
    elif key == ord('c'):
        # 기준선 보정 시작 (양팔을 내리고 가만히 있는 상태에서)
        is_calibrating = True
        calibration_done = False
        calibration_buffer.clear()
        print("[보정 시작] 양팔을 내리고 가만히 있으세요...")
    elif key == ord('d'):
        # 디버그 모드 토글
        DEBUG_MODE = not DEBUG_MODE
        debug_frame_count = 0
        print(f"[디버그 모드] {'ON - 좌표 출력 시작' if DEBUG_MODE else 'OFF'}")
    elif key == ord('l'):
        # CSV 로깅 토글
        CSV_LOGGING = not CSV_LOGGING
        if CSV_LOGGING:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            csv_path = os.path.join(DATA_DIR, f"realtime_coords_{timestamp}.csv")
            CSV_LOG_FILE = open(csv_path, 'w', newline='')
            CSV_WRITER = csv.writer(CSV_LOG_FILE)
            CSV_WRITER.writerow([
                'frame', 'ls_x', 'ls_y', 'rs_x', 'rs_y',
                'le_x', 'le_y', 're_x', 're_y',
                'lw_x', 'lw_y', 'rw_x', 'rw_y',
                'lw_rel_x', 'lw_rel_y', 'rw_rel_x', 'rw_rel_y',
                'l_curl', 'r_curl', 'curl_diff', 'l_emg', 'r_emg'
            ])
            print(f"[CSV 로깅 시작] {csv_path}")
        else:
            if CSV_LOG_FILE:
                CSV_LOG_FILE.close()
                CSV_LOG_FILE = None
                CSV_WRITER = None
            print("[CSV 로깅 종료]")

cap.release()
cv2.destroyAllWindows()
pose.close()
print("종료")
