#!/usr/bin/env python3.12
"""
MediaPipe 설치 검증 스크립트 (Ubuntu 24.04 + Python 3.12)

배포 후 서버에서 이 스크립트를 실행하여 MediaPipe가 정상 작동하는지 확인합니다.

실행 방법:
    python3.12 verify_mediapipe.py
"""

import sys
import os

print("=" * 70)
print("MediaPipe 설치 검증 스크립트")
print("=" * 70)
print()

# ============================================================
# 1. Python 버전 확인
# ============================================================
print("[1/6] Python 버전 확인...")
print(f"  Python: {sys.version}")
print(f"  Version Info: {sys.version_info}")

if sys.version_info.major != 3 or sys.version_info.minor != 12:
    print("  ⚠️  WARNING: Python 3.12가 아닙니다!")
    print("  .pyc 파일(adapter_model.cpython-312.pyc)은 Python 3.12에서만 작동합니다.")
else:
    print("  ✅ Python 3.12 확인됨")
print()

# ============================================================
# 2. Protobuf 버전 확인
# ============================================================
print("[2/6] Protobuf 버전 확인...")
try:
    import google.protobuf
    protobuf_version = google.protobuf.__version__
    print(f"  Protobuf: {protobuf_version}")

    # 버전 체크
    major_version = int(protobuf_version.split('.')[0])
    if major_version == 5:
        print("  ❌ ERROR: Protobuf 5.x는 MediaPipe와 호환되지 않습니다!")
        print("  pip install --force-reinstall protobuf==4.25.3")
        sys.exit(1)
    elif protobuf_version.startswith("3.20"):
        print("  ❌ ERROR: Protobuf 3.20.3은 Python 3.12를 지원하지 않습니다!")
        print("  pip install --force-reinstall protobuf==4.25.3")
        sys.exit(1)
    elif major_version == 4:
        print("  ✅ Protobuf 4.x 확인됨 (호환 가능)")
    else:
        print(f"  ⚠️  WARNING: 예상치 못한 Protobuf 버전입니다: {protobuf_version}")
except ImportError:
    print("  ❌ ERROR: Protobuf를 import할 수 없습니다!")
    print("  pip install protobuf==4.25.3")
    sys.exit(1)
print()

# ============================================================
# 3. MediaPipe 버전 확인
# ============================================================
print("[3/6] MediaPipe 버전 확인...")
try:
    import mediapipe as mp
    mediapipe_version = mp.__version__
    print(f"  MediaPipe: {mediapipe_version}")

    # 버전 체크
    version_parts = mediapipe_version.split('.')
    major = int(version_parts[0])
    minor = int(version_parts[1])

    if major == 0 and minor >= 10:
        print("  ✅ MediaPipe 0.10.x+ 확인됨 (Python 3.12 지원)")
    else:
        print(f"  ⚠️  WARNING: MediaPipe {mediapipe_version}은 Python 3.12를 지원하지 않을 수 있습니다.")
        print("  pip install --force-reinstall mediapipe==0.10.14")
except ImportError:
    print("  ❌ ERROR: MediaPipe를 import할 수 없습니다!")
    print("  pip install mediapipe==0.10.14")
    sys.exit(1)
print()

# ============================================================
# 4. mp.solutions.pose 접근 테스트
# ============================================================
print("[4/6] mp.solutions.pose 접근 테스트...")
try:
    mp_pose = mp.solutions.pose
    print(f"  mp.solutions.pose: {mp_pose}")
    print("  ✅ mp.solutions.pose 접근 성공!")
except AttributeError as e:
    print(f"  ❌ ERROR: {e}")
    print("  MediaPipe 'solutions' attribute를 찾을 수 없습니다.")
    print("  Protobuf 버전과 MediaPipe 버전이 호환되지 않습니다.")
    print()
    print("  해결 방법:")
    print("    pip uninstall -y mediapipe protobuf")
    print("    pip install protobuf==4.25.3")
    print("    pip install mediapipe==0.10.14")
    sys.exit(1)
print()

# ============================================================
# 5. Pose 모델 초기화 테스트
# ============================================================
print("[5/6] Pose 모델 초기화 테스트...")
try:
    pose = mp_pose.Pose(
        static_image_mode=False,
        model_complexity=1,
        min_detection_confidence=0.5,
        min_tracking_confidence=0.5
    )
    print("  ✅ Pose 모델 초기화 성공!")
    pose.close()
except Exception as e:
    print(f"  ❌ ERROR: Pose 모델 초기화 실패: {e}")
    import traceback
    traceback.print_exc()
    sys.exit(1)
print()

# ============================================================
# 6. OpenCV 확인
# ============================================================
print("[6/6] OpenCV 확인...")
try:
    import cv2
    opencv_version = cv2.__version__
    print(f"  OpenCV: {opencv_version}")
    print("  ✅ OpenCV import 성공!")
except ImportError as e:
    print(f"  ❌ ERROR: OpenCV import 실패: {e}")
    print("  Ubuntu 24.04에서 libGL.so.1 에러가 발생하면:")
    print("    apt-get install libgl1")
    sys.exit(1)
print()

# ============================================================
# 7. 환경 변수 확인
# ============================================================
print("[보너스] 환경 변수 확인...")
env_vars = [
    "TF_FORCE_GPU_ALLOW_GROWTH",
    "TF_CPP_MIN_LOG_LEVEL",
    "CUDA_VISIBLE_DEVICES",
    "PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION"
]
for var in env_vars:
    value = os.environ.get(var, "(설정 안 됨)")
    print(f"  {var}: {value}")
print()

# ============================================================
# 최종 결과
# ============================================================
print("=" * 70)
print("✅ 모든 검증 통과!")
print("=" * 70)
print()
print("MediaPipe + Protobuf + Python 3.12 조합이 정상 작동합니다.")
print("AI 추론 프로세스를 실행할 수 있습니다.")
print()
print("다음 단계:")
print("  1. 백엔드 서버 시작: cd backend && uvicorn main:app --host 0.0.0.0")
print("  2. AI 추론 테스트: python3.12 ai_models/realtime/realtime_exercise_runner.py --exercise squat --user_id 1")
print()
