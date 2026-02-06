"""
덤벨컬 통합 실시간 분석 (근육 활성도 + 자세 피드백)

화면 구성:
- 좌: 카메라 + 스켈레톤
- 우: 근육 활성도 그래프 + 자세 피드백

실행: python realtime_bicep_integrated.py
종료: 'q' 키
"""
import os
import sys
import cv2
import numpy as np
# numpy._core 호환 (numpy < 2.0에서 torch pickle 로드 시 필요)
try:
    import numpy._core  # noqa: F401
except ImportError:
    import numpy.core as _np_core
    sys.modules['numpy._core'] = _np_core
    for _k in list(sys.modules.keys()):
        if _k.startswith('numpy.core'):
            sys.modules[_k.replace('numpy.core', 'numpy._core', 1)] = sys.modules[_k]
import math
import torch
import torch.nn as nn
import mediapipe as mp
from collections import deque
from PIL import ImageFont, ImageDraw, Image

# 경로 설정
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CAMERA_DIR = os.path.join(SCRIPT_DIR, "..", "camera")
sys.path.insert(0, SCRIPT_DIR)
sys.path.insert(0, CAMERA_DIR)

from pose_extractor import PoseExtractor
from label_curl_3d import (
    normalize_pts, angle_3d, classify_phase,
    EXTENDED_THRESH, CURLED_THRESH
)

# 설정
DEVICE = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
SEQ_LEN = 30
TARGET_MUSCLE_NAME = "이두박근"

# MediaPipe 인덱스
MP_L_SHOULDER, MP_R_SHOULDER = 11, 12
MP_L_ELBOW, MP_R_ELBOW = 13, 14
MP_L_WRIST, MP_R_WRIST = 15, 16
MP_L_HIP, MP_R_HIP = 23, 24

# Skeleton Connections (Muscle Model Style)
SKELETON_CONNECTIONS = [
    ('L_Shoulder', 'R_Shoulder'), ('L_Shoulder', 'L_Elbow'), ('R_Shoulder', 'R_Elbow'),
    ('L_Elbow', 'L_Wrist'), ('R_Elbow', 'R_Wrist'), ('L_Shoulder', 'L_Hip'), ('R_Shoulder', 'R_Hip')
]

# MediaPipe → 표준 관절 매핑 (label_curl_3d 형식)
MP_TO_CURL_MAP = {
    0:  "Nose", 11: "Left Shoulder", 12: "Right Shoulder",
    13: "Left Elbow", 14: "Right Elbow",
    15: "Left Wrist", 16: "Right Wrist",
    19: "Left Palm", 20: "Right Palm",
    23: "Left Hip", 24: "Right Hip",
}
INTERPOLATED = {
    "Neck":  (11, 12),
    "Waist": (23, 24),
}
BODY_SCALE, Z_SCALE, Z_OFFSET = 180.0, 100.0, -35.0


def put_korean_text(img, text, position, font_size, color):
    """한글 텍스트 그리기"""
    img_pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
    draw = ImageDraw.Draw(img_pil)
    try:
        font = ImageFont.truetype("malgun.ttf", font_size)
    except IOError:
        font = ImageFont.load_default()
    draw.text(position, text, font=font, fill=(color[2], color[1], color[0]))
    return cv2.cvtColor(np.array(img_pil), cv2.COLOR_RGB2BGR)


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
    def __init__(self, input_dim=60, output_dim=2, hidden_dim=64, num_heads=4, num_layers=2, dropout=0.2, seq_len=30):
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

    def forward(self, x):
        x = self.input_proj(x) + self.pos_embed
        x = self.encoder(x)
        x = self.self_attention(x)
        left_out = self.left_head(x)
        right_out = self.right_head(x)
        return torch.cat([left_out, right_out], dim=-1)


class CurlErrorLSTM(nn.Module):
    """BiLSTM + Attention → 오류 2종 분류 (elbow_forward, body_swing)"""
    def __init__(self, input_dim=12, hidden_dim=64, num_layers=2, num_classes=2, dropout=0.3):
        super().__init__()
        self.input_norm = nn.LayerNorm(input_dim)
        self.lstm = nn.LSTM(
            input_size=input_dim, hidden_size=hidden_dim,
            num_layers=num_layers, batch_first=True,
            dropout=dropout if num_layers > 1 else 0, bidirectional=True,
        )
        self.attention = nn.Sequential(nn.Linear(hidden_dim * 2, 1), nn.Tanh())
        self.classifier = nn.Sequential(
            nn.Linear(hidden_dim * 2, 32), nn.ReLU(), nn.Dropout(dropout),
            nn.Linear(32, num_classes),
        )

    def forward(self, x):
        x = self.input_norm(x)
        lstm_out, _ = self.lstm(x)
        attn_weights = torch.softmax(self.attention(lstm_out), dim=1)
        context = (lstm_out * attn_weights).sum(dim=1)
        return self.classifier(context)


def compute_angle(p1, p2, p3):
    """코사인 값 반환 (학습 데이터와 동일한 좌표계)"""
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


def landmarks_to_pts(landmarks):
    """MediaPipe 33관절 → label_curl_3d.py pts 딕셔너리"""
    pts = {}
    for mp_idx, name in MP_TO_CURL_MAP.items():
        lm = landmarks[mp_idx]
        pts[name] = {
            "x": (0.5 - lm[0]) * BODY_SCALE,
            "y": (1.0 - lm[1]) * BODY_SCALE,
            "z": lm[2] * Z_SCALE + Z_OFFSET,
        }
    for name, (i1, i2) in INTERPOLATED.items():
        a, b = landmarks[i1], landmarks[i2]
        pts[name] = {
            "x": (0.5 - (a[0]+b[0])/2) * BODY_SCALE,
            "y": (1.0 - (a[1]+b[1])/2) * BODY_SCALE,
            "z": ((a[2]+b[2])/2) * Z_SCALE + Z_OFFSET,
        }
    # Back = midpoint(Neck, Waist)
    n, w = pts["Neck"], pts["Waist"]
    pts["Back"] = {"x": (n["x"]+w["x"])/2, "y": (n["y"]+w["y"])/2, "z": (n["z"]+w["z"])/2}
    return pts


def extract_features(joints, prev=None, prev2=None, ref_pos=None):
    """피처 추출 (가슴 중앙 기준 상대 좌표 — 학습 데이터와 동일)"""
    ls, rs = joints['L_Shoulder'], joints['R_Shoulder']
    le, re = joints['L_Elbow'], joints['R_Elbow']
    lw, rw = joints['L_Wrist'], joints['R_Wrist']
    lh, rh = joints.get('L_Hip', np.zeros(3)), joints.get('R_Hip', np.zeros(3))

    chest_center = (ls + rs) / 2
    ls_rel = ls - chest_center
    rs_rel = rs - chest_center
    lw_rel = lw - chest_center
    rw_rel = rw - chest_center

    features = []

    # 1. 관절 각도 (코사인)
    l_ea = compute_angle(ls, le, lw)
    r_ea = compute_angle(rs, re, rw)
    features.extend([l_ea, r_ea])
    sc = chest_center
    features.extend([compute_angle(sc, ls, le), compute_angle(sc, rs, re)])

    # 2. 뼈 단위벡터
    for p1, p2 in [(ls, le), (rs, re), (le, lw), (re, rw), (ls, rs)]:
        features.extend(compute_unit_vector(p1, p2).tolist())

    # 3. 보조
    sw = np.linalg.norm(rs - ls)
    features.extend([sw, lw_rel[1] - rw_rel[1], (le - chest_center)[1] - (re - chest_center)[1]])

    # 4. Bicep 특화
    l_curl = (1.0 - l_ea) / 2.0
    r_curl = (1.0 - r_ea) / 2.0
    features.extend([l_curl, r_curl])

    l_wh = ls_rel[1] - lw_rel[1]
    r_wh = rs_rel[1] - rw_rel[1]
    features.extend([l_wh, r_wh])

    vert = np.array([0, 1, 0])
    features.extend([np.dot(compute_unit_vector(le, lw), vert), np.dot(compute_unit_vector(re, rw), vert)])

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

    # 6. 안정성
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


def _build_lstm_pts(landmarks):
    """Raw landmarks → {LShoulder: np.array([x,y,z]), ...} (3D 좌표계)"""
    raw = landmarks_to_pts(landmarks)
    name_map = {
        "Left Shoulder": "LShoulder", "Right Shoulder": "RShoulder",
        "Left Elbow": "LElbow", "Right Elbow": "RElbow",
        "Left Wrist": "LWrist", "Right Wrist": "RWrist",
        "Left Hip": "LHip", "Right Hip": "RHip",
    }
    pts = {}
    for old_name, new_name in name_map.items():
        if old_name in raw:
            v = raw[old_name]
            pts[new_name] = np.array([v["x"], v["y"], v["z"]], dtype=np.float64)
    if "LHip" in pts and "RHip" in pts:
        pts["MidHip"] = (pts["LHip"] + pts["RHip"]) / 2.0
    if "LShoulder" in pts and "RShoulder" in pts:
        pts["ShoulderCenter"] = (pts["LShoulder"] + pts["RShoulder"]) / 2.0
    return pts


def _ang3d(a, b, c):
    """∠ABC (b=꼭지점), degrees"""
    ba, bc = a - b, c - b
    na, nc = np.linalg.norm(ba), np.linalg.norm(bc)
    if na < 1e-6 or nc < 1e-6:
        return 0.0
    return math.degrees(math.acos(np.clip(np.dot(ba, bc) / (na * nc), -1.0, 1.0)))


def compute_frame_features_12d(pts, ref_pts):
    """1프레임 → 12D 특성 (extract_curl_errors.py와 동일한 로직)"""
    feat = np.zeros(12, dtype=np.float64)
    required = ["LShoulder", "RShoulder", "LElbow", "RElbow",
                "LWrist", "RWrist", "LHip", "RHip", "MidHip", "ShoulderCenter"]
    for r in required:
        if r not in pts:
            return feat

    torso_len = np.linalg.norm(pts["ShoulderCenter"] - pts["MidHip"])
    if torso_len < 1e-6:
        torso_len = 1.0

    # 팔꿈치 전방 비율
    for i, side in enumerate(["L", "R"]):
        s, e = pts[side + "Shoulder"], pts[side + "Elbow"]
        horiz = math.sqrt((e[0] - s[0]) ** 2 + (e[2] - s[2]) ** 2)
        vert = abs(e[1] - s[1])
        feat[i] = horiz / (vert + 1e-6)

    # 상완 들림 각도 (MidHip → Shoulder → Elbow)
    feat[2] = _ang3d(pts["MidHip"], pts["LShoulder"], pts["LElbow"]) / 180.0
    feat[3] = _ang3d(pts["MidHip"], pts["RShoulder"], pts["RElbow"]) / 180.0

    # 몸 반동
    spine_vec = pts["ShoulderCenter"] - pts["MidHip"]
    spine_norm = np.linalg.norm(spine_vec)
    if spine_norm > 1e-6:
        feat[4] = math.sqrt(spine_vec[0] ** 2 + spine_vec[2] ** 2) / spine_norm
        feat[5] = math.degrees(math.acos(np.clip(spine_vec[1] / spine_norm, -1.0, 1.0))) / 180.0

    if "MidHip" in ref_pts:
        feat[6] = np.linalg.norm(pts["MidHip"] - ref_pts["MidHip"]) / torso_len
    if "ShoulderCenter" in ref_pts:
        feat[7] = (pts["ShoulderCenter"][1] - ref_pts["ShoulderCenter"][1]) / torso_len

    # 상태 정보
    feat[8] = _ang3d(pts["LShoulder"], pts["LElbow"], pts["LWrist"]) / 180.0
    feat[9] = _ang3d(pts["RShoulder"], pts["RElbow"], pts["RWrist"]) / 180.0
    feat[10] = (feat[8] + feat[9]) / 2.0

    avg_angle = feat[10] * 180.0
    feat[11] = 1.0 if avg_angle >= 140 else (0.0 if avg_angle <= 100 else 0.5)
    return feat


class CurlTracker:
    """실시간 Rep 카운팅 + 피드백"""
    ELBOW_DRIFT_THRESHOLD = 50.0

    def __init__(self, side="R"):
        self.side = side
        self.rep_count = 0
        self.seen_curl = False
        self.started = False
        self.ref_pts = None
        self.phase = "unknown"
        self.prev_phase = "unknown"
        self.angle = None
        self.rep_max_elbow_drift = 0.0
        
        # 피드백 관리
        self.last_rep_feedback = ["바른 자세입니다."]
        self.display_feedback = []

    def update(self, landmarks):
        raw_pts = landmarks_to_pts(landmarks)
        pts = normalize_pts(raw_pts)

        S = self.side + "Shoulder"
        E = self.side + "Elbow"
        W = self.side + "Wrist"

        if S in pts and E in pts and W in pts:
            self.angle = angle_3d(pts[S], pts[E], pts[W])
        else:
            self.angle = None

        self.prev_phase = self.phase
        self.phase = classify_phase(self.angle)

        if not self.started and self.phase == "EXT":
            self.started = True
            self.ref_pts = pts

        rep_completed = False
        if self.started:
            if self.phase == "CURL" and self.prev_phase != "CURL":
                self.seen_curl = True
            elif self.phase == "CURL":
                self.seen_curl = True
            elif self.phase == "EXT" and self.seen_curl:
                self.rep_count += 1
                self.seen_curl = False
                rep_completed = True

        if self.ref_pts is None:
            self.ref_pts = pts
            
        # Elbow Drift 체크 (간소화)
        if self.phase == "CURL":
            # 기준점 대비 얼마나 벌어졌는지 체크 (구현 필요 시 추가)
            pass

        # Rep 종료 즉시 피드백 생성 및 표시
        if rep_completed:
            msgs = []
            # 임시: 드리프트 로직이 여기서는 약함. 데모용 메시지 로직
            # if self.rep_max_elbow_drift > ...: msgs.append("팔꿈치 고정!")
            
            if not msgs:
                msgs = ["완벽한 자세!"]
            
            self.last_rep_feedback = msgs
            self.display_feedback = self.last_rep_feedback
            self.rep_max_elbow_drift = 0.0
        
        # UP(CURL) 시작 시 피드백 지우기 (옵션: 스쿼트처럼 하려면)
        if self.phase == "CURL" and self.prev_phase != "CURL":
            self.display_feedback = []

    def get_display_feedback(self):
        return self.display_feedback


# ================== 메인 루프 ==================
def main():
    # 모델 로드
    import sys

    model_path_my = os.path.join(SCRIPT_DIR, 'my_bicep_model.pth')
    model_path_best = os.path.join(SCRIPT_DIR, 'best_bicep_motion.pth')
    model_path_final = os.path.join(SCRIPT_DIR, 'final_bicep_motion.pth')

    # 두 모델 모두 로드 (p키로 전환 가능)
    models = {}

    # 개인화 모델 로드
    if os.path.exists(model_path_my):
        ckpt = torch.load(model_path_my, map_location=DEVICE, weights_only=False)
        m = BicepEMGModel(
            input_dim=ckpt.get('input_dim', 63),
            output_dim=ckpt.get('output_dim', 2),
            hidden_dim=ckpt.get('hidden_dim', 64),
            num_heads=ckpt.get('num_heads', 4),
            num_layers=ckpt.get('num_layers', 2),
            seq_len=SEQ_LEN
        ).to(DEVICE)
        m.load_state_dict(ckpt['model_state_dict'], strict=False)
        m.eval()
        models['personal'] = {
            'model': m,
            'uses_logits': ckpt.get('uses_logits', True),
            'use_normalized': True,  # 개인화 모델: 정규화 좌표
            'name': 'PERSONALIZED (MY)',
            'coord': '정규화(pose_landmarks)'
        }
        print(f"[모델 로드] 개인화 모델: {model_path_my}")

    # 일반 모델 로드
    general_path = model_path_best if os.path.exists(model_path_best) else model_path_final
    if os.path.exists(general_path):
        ckpt = torch.load(general_path, map_location=DEVICE, weights_only=False)
        m = BicepEMGModel(
            input_dim=ckpt.get('input_dim', 63),
            output_dim=ckpt.get('output_dim', 2),
            hidden_dim=ckpt.get('hidden_dim', 64),
            num_heads=ckpt.get('num_heads', 4),
            num_layers=ckpt.get('num_layers', 2),
            seq_len=SEQ_LEN
        ).to(DEVICE)
        m.load_state_dict(ckpt['model_state_dict'], strict=False)
        m.eval()
        models['general'] = {
            'model': m,
            'uses_logits': ckpt.get('uses_logits', True),
            'use_normalized': False,  # 일반 모델: 월드 좌표
            'name': 'GENERAL',
            'coord': '월드(pose_world_landmarks)'
        }
        print(f"[모델 로드] 일반 모델: {general_path}")

    # 현재 사용 모델 (기본: 개인화 우선)
    use_personal = 'personal' in models

    def get_current_model():
        if use_personal and 'personal' in models:
            return models['personal']
        elif 'general' in models:
            return models['general']
        return None

    current = get_current_model()
    if current:
        print(f"[현재 모델] {current['name']} | 좌표계={current['coord']}")
    else:
        print("[경고] 로드된 모델이 없습니다!")

    # LSTM 피드백 모델 로드
    lstm_model = None
    lstm_path = os.path.join(SCRIPT_DIR, 'curl_error_lstm.pth')
    if os.path.exists(lstm_path):
        lstm_ckpt = torch.load(lstm_path, map_location=DEVICE, weights_only=False)
        lstm_model = CurlErrorLSTM(
            input_dim=lstm_ckpt.get('input_dim', 12),
            hidden_dim=lstm_ckpt.get('hidden_dim', 64),
            num_layers=lstm_ckpt.get('num_layers', 2),
            num_classes=lstm_ckpt.get('num_classes', 2),
            dropout=lstm_ckpt.get('dropout', 0.3),
        ).to(DEVICE)
        lstm_model.load_state_dict(lstm_ckpt['model_state_dict'])
        lstm_model.eval()
        print(f"[LSTM 로드] {lstm_path} | val_f1={lstm_ckpt.get('val_f1', '?')}")
    else:
        print(f"[경고] LSTM 모델 없음: {lstm_path}")

    # 카메라 초기화
    extractor = PoseExtractor(camera_index=0)
    extractor.start()

    # 상태
    feature_buffer = deque(maxlen=SEQ_LEN)
    left_history = deque([0]*100, maxlen=100)
    right_history = deque([0]*100, maxlen=100)
    angles_history = deque(maxlen=3)
    joints_history = deque(maxlen=3)
    ref_shoulder_buffer = deque(maxlen=30)
    ref_pos = None
    tracker = CurlTracker(side="L")  # MP Left = 사용자 오른팔

    # LSTM 피드백 상태
    lstm_feat_buffer = deque(maxlen=16)
    lstm_ref_pts = None
    lstm_ref_buffer = deque(maxlen=10)
    lstm_pred_history = deque(maxlen=5)
    current_feedback = []

    mp_drawing = mp.solutions.drawing_utils
    mp_pose = mp.solutions.pose

    print("=" * 60)
    print("  덤벨컬 통합 분석 (근육 활성도 + 자세 피드백)")
    print("=" * 60)
    print("  종료: 'q' 키")
    print("=" * 60)

    while True:
        result = extractor.get_frame()
        if result is None:
            break

        frame = result['frame']

        # 시각화용: 항상 정규화 좌표 사용 (화면에 올바르게 그려짐)
        viz_landmarks = result['landmarks']  # 정규화 좌표 (0~1)

        # 모델 추론용: 모델에 따라 좌표계 선택
        # - 개인화 모델: pose_landmarks (정규화, 안정적인 Z)
        # - 일반 모델: pose_world_landmarks (미터 단위, 실제 깊이)
        if use_normalized_landmarks:
            model_landmarks = result['landmarks']  # 정규화 좌표 (0~1)
        else:
            model_landmarks = result['world_landmarks']  # 월드 좌표 (미터)

        left_emg, right_emg = 0, 0
        joints = {} # 피처 추출용
        viz_joints = {} # 시각화용

        if model_landmarks and viz_landmarks:
            # 피처 추출용 joints (모델에 맞는 좌표계 사용)
            joints = {
                'L_Shoulder': np.array([model_landmarks[MP_L_SHOULDER][0], model_landmarks[MP_L_SHOULDER][1], model_landmarks[MP_L_SHOULDER][2]]),
                'R_Shoulder': np.array([model_landmarks[MP_R_SHOULDER][0], model_landmarks[MP_R_SHOULDER][1], model_landmarks[MP_R_SHOULDER][2]]),
                'L_Elbow': np.array([model_landmarks[MP_L_ELBOW][0], model_landmarks[MP_L_ELBOW][1], model_landmarks[MP_L_ELBOW][2]]),
                'R_Elbow': np.array([model_landmarks[MP_R_ELBOW][0], model_landmarks[MP_R_ELBOW][1], model_landmarks[MP_R_ELBOW][2]]),
                'L_Wrist': np.array([model_landmarks[MP_L_WRIST][0], model_landmarks[MP_L_WRIST][1], model_landmarks[MP_L_WRIST][2]]),
                'R_Wrist': np.array([model_landmarks[MP_R_WRIST][0], model_landmarks[MP_R_WRIST][1], model_landmarks[MP_R_WRIST][2]]),
                'L_Hip': np.array([model_landmarks[MP_L_HIP][0], model_landmarks[MP_L_HIP][1], model_landmarks[MP_L_HIP][2]]),
                'R_Hip': np.array([model_landmarks[MP_R_HIP][0], model_landmarks[MP_R_HIP][1], model_landmarks[MP_R_HIP][2]]),
            }

            # 시각화용 joints (항상 정규화 좌표 사용)
            viz_joints = {
                'L_Shoulder': np.array([viz_landmarks[MP_L_SHOULDER][0], viz_landmarks[MP_L_SHOULDER][1], viz_landmarks[MP_L_SHOULDER][2]]),
                'R_Shoulder': np.array([viz_landmarks[MP_R_SHOULDER][0], viz_landmarks[MP_R_SHOULDER][1], viz_landmarks[MP_R_SHOULDER][2]]),
                'L_Elbow': np.array([viz_landmarks[MP_L_ELBOW][0], viz_landmarks[MP_L_ELBOW][1], viz_landmarks[MP_L_ELBOW][2]]),
                'R_Elbow': np.array([viz_landmarks[MP_R_ELBOW][0], viz_landmarks[MP_R_ELBOW][1], viz_landmarks[MP_R_ELBOW][2]]),
                'L_Wrist': np.array([viz_landmarks[MP_L_WRIST][0], viz_landmarks[MP_L_WRIST][1], viz_landmarks[MP_L_WRIST][2]]),
                'R_Wrist': np.array([viz_landmarks[MP_R_WRIST][0], viz_landmarks[MP_R_WRIST][1], viz_landmarks[MP_R_WRIST][2]]),
                'L_Hip': np.array([viz_landmarks[MP_L_HIP][0], viz_landmarks[MP_L_HIP][1], viz_landmarks[MP_L_HIP][2]]),
                'R_Hip': np.array([viz_landmarks[MP_R_HIP][0], viz_landmarks[MP_R_HIP][1], viz_landmarks[MP_R_HIP][2]]),
            }

            # ref_pos 업데이트 (처음 10프레임 평균으로 어깨 기준선)
            ref_shoulder_buffer.append([joints['L_Shoulder'].copy(), joints['R_Shoulder'].copy()])
            if len(ref_shoulder_buffer) >= 10 and ref_pos is None:
                arr = np.array(list(ref_shoulder_buffer))
                ref_pos = np.array([arr[:, 0].mean(0), arr[:, 1].mean(0)])

            # 피처 추출: base + temporal → full
            prev = joints_history[-1] if len(joints_history) >= 1 else None
            prev2 = joints_history[-2] if len(joints_history) >= 2 else None

            base = extract_features(joints, prev, prev2, ref_pos)
            angles = extract_angles(joints)
            angles_history.append(angles)
            joints_history.append(joints.copy())

            vel = angles_history[-1] - angles_history[-2] if len(angles_history) >= 2 else np.zeros(4, dtype=np.float32)
            acc = vel - (angles_history[-2] - angles_history[-3]) if len(angles_history) >= 3 else np.zeros(4, dtype=np.float32)
            motion_mag = np.array([np.abs(vel).sum()], dtype=np.float32)
            extra = np.array([abs(vel[0]) + abs(vel[1]),
                              base[40] + base[41] if len(base) > 41 else 0,
                              motion_mag[0] / 4.0], dtype=np.float32)

            full = np.concatenate([base, vel, acc, motion_mag, vel[:2], acc[:2], extra])
            feature_buffer.append(full)

            # EMG 예측
            if len(feature_buffer) >= SEQ_LEN and model is not None:
                seq = np.array(list(feature_buffer))[-SEQ_LEN:]
                X_tensor = torch.tensor(seq, dtype=torch.float32).unsqueeze(0).to(DEVICE)
                with torch.no_grad():
                    pred = model(X_tensor)
                    if uses_logits:
                        pred = torch.sigmoid(pred)
                    left_emg = int(round(float(torch.clamp(pred[0, -1, 0], 0, 1).item()) * 100))
                    right_emg = int(round(float(torch.clamp(pred[0, -1, 1], 0, 1).item()) * 100))
                    left_history.append(left_emg)
                    right_history.append(right_emg)

            # 자세 피드백 업데이트 (정규화 좌표 사용)
            tracker.update(viz_landmarks)

            # LSTM 피드백 추론 (정규화 좌표 사용)
            if lstm_model is not None:
                lstm_pts = _build_lstm_pts(viz_landmarks)
                if lstm_ref_pts is None:
                    lstm_ref_buffer.append({k: v.copy() for k, v in lstm_pts.items()})
                    if len(lstm_ref_buffer) >= 10:
                        lstm_ref_pts = {}
                        for key in lstm_ref_buffer[0]:
                            lstm_ref_pts[key] = np.mean([p[key] for p in lstm_ref_buffer], axis=0)
                ref_for_lstm = lstm_ref_pts if lstm_ref_pts else lstm_pts
                feat_12d = compute_frame_features_12d(lstm_pts, ref_for_lstm)
                lstm_feat_buffer.append(feat_12d)

                if len(lstm_feat_buffer) >= 16:
                    seq_12 = np.array(list(lstm_feat_buffer), dtype=np.float32)[-16:]
                    X_lstm = torch.tensor(seq_12, dtype=torch.float32).unsqueeze(0).to(DEVICE)
                    with torch.no_grad():
                        logits = lstm_model(X_lstm)
                        probs = torch.sigmoid(logits)[0].cpu().numpy()
                    lstm_pred_history.append(probs)
                    if len(lstm_pred_history) >= 2:
                        avg_p = np.mean(list(lstm_pred_history), axis=0)
                        new_fb = []
                        if avg_p[0] > 0.5:
                            new_fb.append("팔꿈치를 고정하세요!")
                        # if avg_p[1] > 0.5:
                        #     new_fb.append("몸 반동을 줄여주세요!")
                        if not new_fb:
                            new_fb = ["완벽한 자세!"]
                        current_feedback = new_fb


            # 스켈레톤 그리기 (Custom Style) - 시각화용 좌표 사용
            h, w = frame.shape[:2]
            for j1, j2 in SKELETON_CONNECTIONS:
                if j1 in viz_joints and j2 in viz_joints:
                    pt1 = (int(viz_joints[j1][0] * w), int(viz_joints[j1][1] * h))
                    pt2 = (int(viz_joints[j2][0] * w), int(viz_joints[j2][1] * h))
                    cv2.line(frame, pt1, pt2, (255, 255, 255), 2)  # White Lines

            for name, pos in viz_joints.items():
                pt = (int(pos[0] * w), int(pos[1] * h))
                cv2.circle(frame, pt, 5, (0, 255, 0), -1)  # Green Circles

            # 미러링: 스켐레톤 그린 후 flip
            frame = cv2.flip(frame, 1)
            
            # [모델 정보 표시] 좌측 상단 (Cyan 색상)
            cv2.putText(frame, f"Model: {model_type}", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 0), 2)


        h, w = frame.shape[:2]

        # === UI 구성: 좌(카메라) + 우(그래프+피드백) ===
        graph_w, graph_h = 400, h
        canvas = np.zeros((h, w + graph_w, 3), dtype=np.uint8)
        canvas[:h, :w] = frame

        # 우측: 근육 활성도 그래프 (realtime_bicep_motion.py 스타일 유지)
        graph = np.zeros((graph_h, graph_w, 3), dtype=np.uint8)

        # 좌우 막대 그래프
        bar_h = 200
        bar_w = 150
        bar_y = 50

        # 왼쪽 이두박근
        left_height = int(bar_h * left_emg / 100)
        cv2.rectangle(graph, (20, bar_y + bar_h - left_height), (20 + bar_w, bar_y + bar_h), (100, 200, 255), -1)
        cv2.rectangle(graph, (20, bar_y), (20 + bar_w, bar_y + bar_h), (255, 255, 255), 2)
        cv2.putText(graph, f'L: {left_emg}', (30, bar_y + bar_h + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

        # 오른쪽 이두박근
        right_height = int(bar_h * right_emg / 100)
        cv2.rectangle(graph, (220, bar_y + bar_h - right_height), (220 + bar_w, bar_y + bar_h), (100, 255, 100), -1)
        cv2.rectangle(graph, (220, bar_y), (220 + bar_w, bar_y + bar_h), (255, 255, 255), 2)
        cv2.putText(graph, f'R: {right_emg}', (230, bar_y + bar_h + 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

        # === 자세 피드백 정보 (아래쪽) ===
        feedback_y = 300
        
        # 횟수 (한글)
        graph = put_korean_text(graph, f"횟수: {tracker.rep_count}", (20, feedback_y), 30, (255, 255, 255))

        # 단계 (Phase) - 한글, 색상 적용
        phase_color = {
            "EXT": (0, 255, 0),
            "CURL": (0, 165, 255),
            "MID": (200, 200, 200),
        }.get(tracker.phase, (128, 128, 128))
        
        # 단계 텍스트는 표시 (User didn't ask to remove for Bicep, but clean is better. Let's keep phase for now as it helps with gauge logic visualization)
        # Or remove "단계:" prefix to be cleaner? "단계: EXT" -> "EXT"
        # User in squat removed "단계: ...". I will use just English "EXT / CURL" or Korean "이완 / 수축".
        # Let's stick to simple "단계: {phase}" for now using korean helper.
        graph = put_korean_text(graph, f"단계: {tracker.phase}", (20, feedback_y + 40), 24, phase_color)

        # 각도
        angle_val = tracker.angle if tracker.angle is not None else 0
        # cv2.putText(graph, f'{angle_val:.0f} deg', (200, feedback_y + 40), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 200), 1)

        # 피드백 메시지 (LSTM 모델 기반, 폴백: CurlTracker)
        feedback_msgs = current_feedback if current_feedback else tracker.display_feedback
        if feedback_msgs:
            for i, msg in enumerate(feedback_msgs):
                text_color = (0, 255, 0) if "좋습니다" in msg or "완벽" in msg else (0, 0, 255)
                graph = put_korean_text(graph, msg, (20, feedback_y + 80 + i * 30), 20, text_color)

        # 각도 게이지 바 (하단)
        if tracker.angle is not None:
            gauge_y = graph_h - 40
            gauge_w = graph_w - 40
            gauge_h = 20
            # 배경
            cv2.rectangle(graph, (20, gauge_y), (20 + gauge_w, gauge_y + gauge_h), (60, 60, 60), -1)

            # 진행률 (180도 -> 0%, 60도 -> 100% assume range)
            # EXTENDED_THRESH typically ~160, CURLED_THRESH ~60 or so.
            # Let's map 180 -> 40 degrees.
            start_deg = 160.0 # Straight
            target_deg = 50.0 # Curled
            
            if angle_val > start_deg: ratio = 0.0
            elif angle_val < target_deg: ratio = 1.0
            else: ratio = (start_deg - angle_val) / (start_deg - target_deg)
            
            fill_w = int(gauge_w * ratio)
            
            bar_color = (0, 165, 255) if tracker.phase == "CURL" else (0, 255, 0)
            cv2.rectangle(graph, (20, gauge_y), (20 + fill_w, gauge_y + gauge_h), bar_color, -1)
            
            # 테두리
            cv2.rectangle(graph, (20, gauge_y), (20 + gauge_w, gauge_y + gauge_h), (200, 200, 200), 1)
            
            graph = put_korean_text(graph, "Angle", (20 + gauge_w - 50, gauge_y - 25), 16, (200,200,200))

        canvas[:graph_h, w:] = graph
        
        # Buffer Status
        cv2.putText(canvas, f'Buffer: {len(feature_buffer)}/{SEQ_LEN}', (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)

        cv2.imshow('Bicep Curl - Integrated', canvas)

        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    extractor.release()
    print("종료")


if __name__ == "__main__":
    main()
