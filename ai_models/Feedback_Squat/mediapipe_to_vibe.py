"""
MediaPipe 33관절을 VIBE 49관절 형식으로 변환

MediaPipe: 33개 관절 (x, y, z normalized)
VIBE: 49개 관절 (OpenPose 25 + SMPL extra + H36M)
"""

import numpy as np


# MediaPipe 관절 인덱스
class MP:
    NOSE = 0
    LEFT_EYE_INNER = 1
    LEFT_EYE = 2
    LEFT_EYE_OUTER = 3
    RIGHT_EYE_INNER = 4
    RIGHT_EYE = 5
    RIGHT_EYE_OUTER = 6
    LEFT_EAR = 7
    RIGHT_EAR = 8
    MOUTH_LEFT = 9
    MOUTH_RIGHT = 10
    LEFT_SHOULDER = 11
    RIGHT_SHOULDER = 12
    LEFT_ELBOW = 13
    RIGHT_ELBOW = 14
    LEFT_WRIST = 15
    RIGHT_WRIST = 16
    LEFT_PINKY = 17
    RIGHT_PINKY = 18
    LEFT_INDEX = 19
    RIGHT_INDEX = 20
    LEFT_THUMB = 21
    RIGHT_THUMB = 22
    LEFT_HIP = 23
    RIGHT_HIP = 24
    LEFT_KNEE = 25
    RIGHT_KNEE = 26
    LEFT_ANKLE = 27
    RIGHT_ANKLE = 28
    LEFT_HEEL = 29
    RIGHT_HEEL = 30
    LEFT_FOOT_INDEX = 31
    RIGHT_FOOT_INDEX = 32


# VIBE 49관절 (OpenPose 기준)
class VIBE:
    NOSE = 0
    NECK = 1
    R_SHOULDER = 2
    R_ELBOW = 3
    R_WRIST = 4
    L_SHOULDER = 5
    L_ELBOW = 6
    L_WRIST = 7
    MID_HIP = 8
    R_HIP = 9
    R_KNEE = 10
    R_ANKLE = 11
    L_HIP = 12
    L_KNEE = 13
    L_ANKLE = 14
    R_EYE = 15
    L_EYE = 16
    R_EAR = 17
    L_EAR = 18
    L_BIG_TOE = 19
    L_SMALL_TOE = 20
    L_HEEL = 21
    R_BIG_TOE = 22
    R_SMALL_TOE = 23
    R_HEEL = 24
    # Extra joints (25~49)
    PELVIS_MPII = 39
    THORAX_MPII = 40
    SPINE_H36M = 41
    HEAD_H36M = 43


def convert_mediapipe_to_vibe49(mp_landmarks, img_width=640, img_height=480):
    """
    MediaPipe 33관절을 VIBE 49관절 형식으로 변환

    Args:
        mp_landmarks: MediaPipe landmarks (33개)
                     - list of [x, y, z] (normalized 0~1)
                     - 또는 numpy array (33, 3)
        img_width: 이미지 너비 (픽셀 변환용)
        img_height: 이미지 높이

    Returns:
        numpy array (49, 3): VIBE 형식 관절 좌표 (픽셀 단위, z는 depth)
    """
    # numpy array로 변환
    if isinstance(mp_landmarks, list):
        mp_coords = np.array(mp_landmarks)  # (33, 3)
    else:
        mp_coords = mp_landmarks

    # 정규화된 좌표를 픽셀로 변환 (x, y만)
    coords = mp_coords.copy()
    coords[:, 0] *= img_width
    coords[:, 1] *= img_height
    # z는 그대로 (depth, MediaPipe의 z는 hip 중심 기준 상대 거리)

    # VIBE 49관절 초기화 (0으로)
    vibe_joints = np.zeros((49, 3), dtype=np.float32)

    # 직접 매핑
    vibe_joints[VIBE.NOSE] = coords[MP.NOSE]
    vibe_joints[VIBE.R_SHOULDER] = coords[MP.RIGHT_SHOULDER]
    vibe_joints[VIBE.R_ELBOW] = coords[MP.RIGHT_ELBOW]
    vibe_joints[VIBE.R_WRIST] = coords[MP.RIGHT_WRIST]
    vibe_joints[VIBE.L_SHOULDER] = coords[MP.LEFT_SHOULDER]
    vibe_joints[VIBE.L_ELBOW] = coords[MP.LEFT_ELBOW]
    vibe_joints[VIBE.L_WRIST] = coords[MP.LEFT_WRIST]
    vibe_joints[VIBE.R_HIP] = coords[MP.RIGHT_HIP]
    vibe_joints[VIBE.R_KNEE] = coords[MP.RIGHT_KNEE]
    vibe_joints[VIBE.R_ANKLE] = coords[MP.RIGHT_ANKLE]
    vibe_joints[VIBE.L_HIP] = coords[MP.LEFT_HIP]
    vibe_joints[VIBE.L_KNEE] = coords[MP.LEFT_KNEE]
    vibe_joints[VIBE.L_ANKLE] = coords[MP.LEFT_ANKLE]
    vibe_joints[VIBE.R_EYE] = coords[MP.RIGHT_EYE]
    vibe_joints[VIBE.L_EYE] = coords[MP.LEFT_EYE]
    vibe_joints[VIBE.R_EAR] = coords[MP.RIGHT_EAR]
    vibe_joints[VIBE.L_EAR] = coords[MP.LEFT_EAR]
    vibe_joints[VIBE.L_HEEL] = coords[MP.LEFT_HEEL]
    vibe_joints[VIBE.R_HEEL] = coords[MP.RIGHT_HEEL]
    vibe_joints[VIBE.L_BIG_TOE] = coords[MP.LEFT_FOOT_INDEX]
    vibe_joints[VIBE.R_BIG_TOE] = coords[MP.RIGHT_FOOT_INDEX]

    # 보간으로 생성
    # NECK: 양쪽 어깨의 중간점
    vibe_joints[VIBE.NECK] = (coords[MP.LEFT_SHOULDER] + coords[MP.RIGHT_SHOULDER]) / 2

    # MID_HIP: 양쪽 엉덩이의 중간점
    vibe_joints[VIBE.MID_HIP] = (coords[MP.LEFT_HIP] + coords[MP.RIGHT_HIP]) / 2

    # PELVIS_MPII: MID_HIP와 동일
    vibe_joints[VIBE.PELVIS_MPII] = vibe_joints[VIBE.MID_HIP]

    # THORAX_MPII: NECK와 MID_HIP의 중간
    vibe_joints[VIBE.THORAX_MPII] = (vibe_joints[VIBE.NECK] + vibe_joints[VIBE.MID_HIP]) / 2

    # SPINE_H36M: MID_HIP와 NECK 사이 (1/3 지점)
    vibe_joints[VIBE.SPINE_H36M] = vibe_joints[VIBE.MID_HIP] + \
        (vibe_joints[VIBE.NECK] - vibe_joints[VIBE.MID_HIP]) * 0.33

    # HEAD_H36M: 코와 귀의 중간 위
    vibe_joints[VIBE.HEAD_H36M] = coords[MP.NOSE] + \
        (coords[MP.LEFT_EAR] + coords[MP.RIGHT_EAR]) / 2 - coords[MP.NOSE]

    # SMALL_TOE: BIG_TOE와 동일 (MediaPipe는 발가락 구분 없음)
    vibe_joints[VIBE.L_SMALL_TOE] = vibe_joints[VIBE.L_BIG_TOE]
    vibe_joints[VIBE.R_SMALL_TOE] = vibe_joints[VIBE.R_BIG_TOE]

    return vibe_joints


def normalize_to_3d_meters(vibe_joints, img_width=640, img_height=480, depth_scale=1.0):
    """
    픽셀 좌표를 3D 미터 단위로 정규화 (간이 버전)

    Args:
        vibe_joints: (49, 3) 픽셀 단위 좌표
        img_width, img_height: 이미지 크기
        depth_scale: z좌표 스케일 (조정 파라미터)

    Returns:
        (49, 3) 미터 단위 좌표 (대략적)
    """
    joints = vibe_joints.copy()

    # X, Y를 이미지 중심 기준 정규화 (-1 ~ 1)
    joints[:, 0] = (joints[:, 0] - img_width / 2) / (img_width / 2)
    joints[:, 1] = (joints[:, 1] - img_height / 2) / (img_height / 2)

    # Z는 스케일만 조정 (MediaPipe z는 이미 hip 기준 상대 거리)
    joints[:, 2] *= depth_scale

    # Y축 반전 (OpenCV는 아래가 +, VIBE는 위가 -)
    joints[:, 1] = -joints[:, 1]

    return joints


if __name__ == "__main__":
    # 테스트
    import sys
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "camera"))
    from pose_extractor import PoseExtractor

    extractor = PoseExtractor()
    extractor.start()
    print("MediaPipe → VIBE 변환 테스트 (종료: q)")

    while True:
        result = extractor.get_frame()
        if result is None:
            break

        frame = result['frame']
        landmarks = result['landmarks']

        if landmarks:
            # MediaPipe 33 → VIBE 49
            vibe_joints = convert_mediapipe_to_vibe49(
                landmarks,
                img_width=frame.shape[1],
                img_height=frame.shape[0]
            )
            print(f"VIBE joints shape: {vibe_joints.shape}")
            print(f"Sample joints - Nose: {vibe_joints[0]}, MidHip: {vibe_joints[8]}")

        import cv2
        cv2.imshow("Test", frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

    extractor.release()
