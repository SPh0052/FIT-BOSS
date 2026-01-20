import cv2
import mediapipe as mp
import json
import os

mp_drawing = mp.solutions.drawing_utils
mp_drawing_styles = mp.solutions.drawing_styles
mp_holistic = mp.solutions.holistic

# 배경색 설정 (현재 코드에서는 사용하지 않지만 남겨둠)
BG_COLOR = (192, 192, 192)

# 랜드마크 데이터 추출 함수
def extract_landmark_data(landmarks, landmark_enum=None):
    if landmark_enum is not None:
        return [
            {
                'name': landmark_enum(lm_idx).name,
                'x': lm.x,
                'y': lm.y,
                'z': lm.z,
                'visibility': lm.visibility if hasattr(lm, 'visibility') else None
            }
            for lm_idx, lm in enumerate(landmarks.landmark)
        ]
    else:
        return [
            {
                'index': lm_idx,
                'x': lm.x,
                'y': lm.y,
                'z': lm.z,
                'visibility': lm.visibility if hasattr(lm, 'visibility') else None
            }
            for lm_idx, lm in enumerate(landmarks.landmark)
        ]

output_image_dir = 'cam_output_images'
output_json_dir = 'cam_output_json'

os.makedirs(output_image_dir, exist_ok=True)
os.makedirs(output_json_dir, exist_ok=True)

cap = cv2.VideoCapture(0)
if not cap.isOpened():
    raise RuntimeError("카메라를 열 수 없습니다. (VideoCapture(0) 실패)")

frame_count = 0

with mp_holistic.Holistic(
    static_image_mode=False,
    model_complexity=2,
    enable_segmentation=True,
    refine_face_landmarks=True
) as holistic:

    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        # MediaPipe 처리
        image = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        image.flags.writeable = False
        results = holistic.process(image)
        image.flags.writeable = True

        # 1) 랜드마크 데이터 처리 및 저장 (★ while 안으로 이동)
        landmarks = {}

        if results.pose_landmarks:
            landmarks['pose_landmarks'] = extract_landmark_data(
                results.pose_landmarks, mp_holistic.PoseLandmark
            )
        if results.face_landmarks:
            landmarks['face_landmarks'] = extract_landmark_data(results.face_landmarks)
        if results.left_hand_landmarks:
            landmarks['left_hand_landmarks'] = extract_landmark_data(
                results.left_hand_landmarks, mp_holistic.HandLandmark
            )
        if results.right_hand_landmarks:
            landmarks['right_hand_landmarks'] = extract_landmark_data(
                results.right_hand_landmarks, mp_holistic.HandLandmark
            )

        pose_data = {
            'frame_index': frame_count,
            'landmarks': landmarks
        }

        # 2) JSON 파일 저장 (★ while 안, 인코딩/한글 옵션 추가)
        json_file_path = os.path.join(output_json_dir, f'pose_data_{frame_count}.json')
        with open(json_file_path, 'w', encoding='utf-8') as json_file:
            json.dump(pose_data, json_file, indent=2, ensure_ascii=False)

        # 3) 이미지에 랜드마크 그리기 (★ None 체크 추가)
        annotated_image = frame.copy()

        if results.left_hand_landmarks:
            mp_drawing.draw_landmarks(
                annotated_image, results.left_hand_landmarks, mp_holistic.HAND_CONNECTIONS
            )
        if results.right_hand_landmarks:
            mp_drawing.draw_landmarks(
                annotated_image, results.right_hand_landmarks, mp_holistic.HAND_CONNECTIONS
            )

        if results.face_landmarks:
            for landmark in results.face_landmarks.landmark:
                x = int(landmark.x * annotated_image.shape[1])
                y = int(landmark.y * annotated_image.shape[0])
                cv2.circle(annotated_image, (x, y), 1, (0, 255, 0), -1)

        if results.pose_landmarks:
            mp_drawing.draw_landmarks(
                annotated_image,
                results.pose_landmarks,
                mp_holistic.POSE_CONNECTIONS,
                landmark_drawing_spec=mp_drawing_styles.get_default_pose_landmarks_style()
            )

        # 4) 랜드마크가 표시된 이미지 저장 (★ while 안)
        image_file_path = os.path.join(output_image_dir, f'annotated_image_{frame_count}.png')
        cv2.imwrite(image_file_path, annotated_image)

        frame_count += 1

        cv2.imshow('MediaPipe Holistic', annotated_image)
        if cv2.waitKey(5) & 0xFF == 27:  # ESC
            break

cap.release()
cv2.destroyAllWindows()

print(f"Total number of frames processed: {frame_count}")
