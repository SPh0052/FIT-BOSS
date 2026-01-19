import pyrealsense2 as rs
import numpy as np
import cv2
import time
from collections import deque
import mediapipe as mp
import torch
from ultralytics import YOLO

class FitnessPoseTracker:
    def __init__(self):
        self.setup_cuda()
        self.setup_realsense()
        self.setup_mediapipe_hands()
        self.setup_yolo_pose()
        
        self.fps_queue = deque(maxlen=30)
        self.last_time = time.time()
        
    def setup_cuda(self):
        """CUDA 강제 설정"""
        print("\n=== CUDA 설정 ===")
        
        if torch.cuda.is_available():
            print(f"✓ PyTorch CUDA 사용 가능")
            print(f"✓ CUDA 버전: {torch.version.cuda}")
            print(f"✓ GPU: {torch.cuda.get_device_name(0)}")
            
            torch.cuda.set_device(0)
            torch.backends.cudnn.benchmark = True
            self.device = 'cuda'
            self.use_cuda = True
        else:
            print("⚠ CUDA 사용 불가")
            self.device = 'cpu'
            self.use_cuda = False
        print()
        
    def setup_realsense(self):
        """RealSense + 카메라 내부 파라미터"""
        print("=== RealSense 초기화 ===")
        
        ctx = rs.context()
        devices = ctx.query_devices()
        if len(devices) == 0:
            raise RuntimeError("카메라 없음")
        
        device = devices[0]
        print(f"✓ {device.get_info(rs.camera_info.name)}")
        
        self.pipeline = rs.pipeline()
        self.config = rs.config()
        self.config.enable_stream(rs.stream.depth, 1280, 720, rs.format.z16, 30)
        self.config.enable_stream(rs.stream.color, 1280, 720, rs.format.bgr8, 30)
        
        self.profile = self.pipeline.start(self.config)
        
        # Depth 스케일
        depth_sensor = self.profile.get_device().first_depth_sensor()
        self.depth_scale = depth_sensor.get_depth_scale()
        print(f"✓ Depth Scale: {self.depth_scale}")
        
        # 카메라 내부 파라미터 (intrinsics)
        color_profile = self.profile.get_stream(rs.stream.color)
        self.intrinsics = color_profile.as_video_stream_profile().get_intrinsics()
        
        print(f"✓ 해상도: {self.intrinsics.width}x{self.intrinsics.height}")
        print(f"✓ 초점거리: fx={self.intrinsics.fx:.1f}, fy={self.intrinsics.fy:.1f}")
        print(f"✓ 중심점: cx={self.intrinsics.ppx:.1f}, cy={self.intrinsics.ppy:.1f}")
        
        self.align = rs.align(rs.stream.color)
        
        for _ in range(30):
            self.pipeline.wait_for_frames()
        print("✓ 완료\n")
    
    def setup_mediapipe_hands(self):
        """MediaPipe Hands"""
        print("=== MediaPipe Hands ===")
        self.mp_hands = mp.solutions.hands
        self.hands = self.mp_hands.Hands(
            max_num_hands=2,
            min_detection_confidence=0.7,
            min_tracking_confidence=0.7
        )
        self.mp_drawing = mp.solutions.drawing_utils
        self.mp_drawing_styles = mp.solutions.drawing_styles
        print("✓ 완료\n")
    
    def setup_yolo_pose(self):
        """YOLOv8-pose"""
        print("=== YOLOv8-pose ===")
        
        self.pose_model = YOLO('yolov8m-pose.pt')
        
        if self.use_cuda:
            self.pose_model.to(self.device)
            print(f"✓ GPU 로드 완료")
        else:
            print("✓ CPU 모드")
        print()
    
    def get_depth_at_pixel(self, depth_frame, x, y):
        """특정 픽셀의 depth 값 (미터)"""
        depth = np.asanyarray(depth_frame.get_data())
        h, w = depth.shape
        
        if not (0 <= x < w and 0 <= y < h):
            return None
        
        # 5x5 윈도우의 중앙값
        window = depth[max(0,y-2):min(h,y+3), max(0,x-2):min(w,x+3)]
        valid = window[window > 0]
        
        if len(valid) == 0:
            return None
        
        return np.median(valid) * self.depth_scale
    
    def pixel_to_3d(self, x, y, depth):
        """2D 픽셀 + Depth → 3D 좌표 (미터)"""
        if depth is None or depth <= 0:
            return None
        
        # RealSense SDK의 deproject 함수 사용
        # 정확한 3D 좌표 계산
        point_3d = rs.rs2_deproject_pixel_to_point(
            self.intrinsics,
            [x, y],
            depth
        )
        
        return {
            'x': point_3d[0],  # 미터
            'y': point_3d[1],  # 미터
            'z': point_3d[2]   # 미터 (카메라로부터 거리)
        }
    
    def calculate_3d_distance(self, kp1, kp2):
        """두 키포인트 간 실제 3D 거리 (미터)"""
        # 3D 좌표가 있는지 확인
        if 'x3d' not in kp1 or 'x3d' not in kp2:
            return None
        
        if kp1['x3d'] is None or kp2['x3d'] is None:
            return None
        
        # 유클리드 거리
        dx = kp1['x3d']['x'] - kp2['x3d']['x']
        dy = kp1['x3d']['y'] - kp2['x3d']['y']
        dz = kp1['x3d']['z'] - kp2['x3d']['z']
        
        distance = np.sqrt(dx**2 + dy**2 + dz**2)
        
        return distance
    
    def calculate_segment_distances(self, keypoints):
        """모든 인접 포인트 간 거리"""
        segments = {
            # 상체
            'shoulder_width': ('left_shoulder', 'right_shoulder'),
            'left_upper_arm': ('left_shoulder', 'left_elbow'),
            'left_forearm': ('left_elbow', 'left_wrist'),
            'right_upper_arm': ('right_shoulder', 'right_elbow'),
            'right_forearm': ('right_elbow', 'right_wrist'),
            
            # 몸통
            'left_torso': ('left_shoulder', 'left_hip'),
            'right_torso': ('right_shoulder', 'right_hip'),
            'hip_width': ('left_hip', 'right_hip'),
            
            # 하체
            'left_thigh': ('left_hip', 'left_knee'),
            'left_shin': ('left_knee', 'left_ankle'),
            'right_thigh': ('right_hip', 'right_knee'),
            'right_shin': ('right_knee', 'right_ankle'),
        }
        
        distances = {}
        for name, (p1, p2) in segments.items():
            if p1 in keypoints and p2 in keypoints:
                dist = self.calculate_3d_distance(keypoints[p1], keypoints[p2])
                if dist and dist > 0.01:  # 최소 1cm
                    distances[name] = dist
        
        return distances
    
    def detect_hands(self, image, depth_frame):
        """손 검출"""
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        results = self.hands.process(rgb)
        
        hands_data = []
        if results.multi_hand_landmarks:
            for idx, landmarks in enumerate(results.multi_hand_landmarks):
                label = results.multi_handedness[idx].classification[0].label
                h, w = image.shape[:2]
                
                palm = landmarks.landmark[0]
                px, py = int(palm.x * w), int(palm.y * h)
                dist = self.get_depth_at_pixel(depth_frame, px, py)
                
                hands_data.append({
                    'label': label,
                    'landmarks': landmarks,
                    'palm': (px, py),
                    'distance': dist
                })
        
        return hands_data
    
    def detect_pose(self, image, depth_frame):
        """신체 포즈 (YOLOv8) + 3D 좌표"""
        results = self.pose_model(image, verbose=False, device=self.device)
        
        if len(results) == 0 or results[0].keypoints is None:
            return None
        
        kp = results[0].keypoints.data[0].cpu().numpy()
        
        names = ['nose','left_eye','right_eye','left_ear','right_ear',
                'left_shoulder','right_shoulder','left_elbow','right_elbow',
                'left_wrist','right_wrist','left_hip','right_hip',
                'left_knee','right_knee','left_ankle','right_ankle']
        
        keypoints = {}
        for i, name in enumerate(names):
            x, y, conf = kp[i]
            if conf > 0.5:
                # 2D 픽셀 좌표
                px, py = int(x), int(y)
                
                # Depth 값
                depth = self.get_depth_at_pixel(depth_frame, px, py)
                
                # 3D 좌표 계산
                point_3d = self.pixel_to_3d(px, py, depth) if depth else None
                
                keypoints[name] = {
                    'x': px,           # 2D 픽셀 x
                    'y': py,           # 2D 픽셀 y
                    'z': depth,        # 카메라로부터 거리 (미터)
                    'x3d': point_3d,   # 3D 좌표 (미터)
                    'conf': float(conf)
                }
        
        return keypoints
    
    def calculate_angle(self, p1, p2, p3, kp):
        """각도 계산"""
        if not all(p in kp for p in [p1,p2,p3]):
            return None
        
        a = np.array([kp[p1]['x'], kp[p1]['y']])
        b = np.array([kp[p2]['x'], kp[p2]['y']])
        c = np.array([kp[p3]['x'], kp[p3]['y']])
        
        ba, bc = a - b, c - b
        cos = np.dot(ba, bc) / (np.linalg.norm(ba) * np.linalg.norm(bc) + 1e-6)
        return np.degrees(np.arccos(np.clip(cos, -1, 1)))
    
    def analyze_form(self, keypoints):
        """자세 분석"""
        if not keypoints:
            return None
        
        analysis = {'checks': []}
        
        # 무릎 각도
        for side in ['left', 'right']:
            angle = self.calculate_angle(f'{side}_hip', f'{side}_knee', f'{side}_ankle', keypoints)
            if angle:
                analysis[f'knee_{side}'] = angle
                status = "✓ 양호" if 90 <= angle <= 120 else "⚠ 조정"
                analysis['checks'].append(f"{status} {side.title()} 무릎: {angle:.0f}°")
        
        # 세그먼트 거리
        distances = self.calculate_segment_distances(keypoints)
        analysis['segment_distances'] = distances
        
        return analysis
    
    def draw_hands(self, image, hands_data):
        """손 그리기"""
        for hand in hands_data:
            self.mp_drawing.draw_landmarks(
                image, hand['landmarks'], self.mp_hands.HAND_CONNECTIONS,
                self.mp_drawing_styles.get_default_hand_landmarks_style(),
                self.mp_drawing_styles.get_default_hand_connections_style()
            )
            
            px, py = hand['palm']
            text = f"{hand['label']}"
            if hand['distance']:
                text += f" {hand['distance']:.2f}m"
            
            cv2.circle(image, (px, py), 8, (0,255,0), -1)
            cv2.putText(image, text, (px, py-10),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0,255,0), 2)
        
        return image
    
    def draw_pose(self, image, keypoints, analysis, show_distances=True):
        """포즈 + 거리"""
        if not keypoints:
            return image
        
        skeleton = [
            ('left_shoulder','right_shoulder', 'shoulder_width'),
            ('left_shoulder','left_elbow', 'left_upper_arm'),
            ('left_elbow','left_wrist', 'left_forearm'),
            ('right_shoulder','right_elbow', 'right_upper_arm'),
            ('right_elbow','right_wrist', 'right_forearm'),
            ('left_shoulder','left_hip', 'left_torso'),
            ('right_shoulder','right_hip', 'right_torso'),
            ('left_hip','right_hip', 'hip_width'),
            ('left_hip','left_knee', 'left_thigh'),
            ('left_knee','left_ankle', 'left_shin'),
            ('right_hip','right_knee', 'right_thigh'),
            ('right_knee','right_ankle', 'right_shin'),
        ]
        
        distances = analysis.get('segment_distances', {}) if analysis else {}
        
        for s, e, dist_name in skeleton:
            if s in keypoints and e in keypoints:
                p1 = (keypoints[s]['x'], keypoints[s]['y'])
                p2 = (keypoints[e]['x'], keypoints[e]['y'])
                
                cv2.line(image, p1, p2, (0,255,0), 3)
                
                # 거리 표시
                if show_distances and dist_name in distances:
                    mid_x = (p1[0] + p2[0]) // 2
                    mid_y = (p1[1] + p2[1]) // 2
                    
                    dist_cm = distances[dist_name] * 100
                    text = f"{dist_cm:.1f}cm"
                    
                    (tw, th), _ = cv2.getTextSize(text, cv2.FONT_HERSHEY_SIMPLEX, 0.5, 2)
                    cv2.rectangle(image, 
                                 (mid_x - tw//2 - 3, mid_y - th - 5),
                                 (mid_x + tw//2 + 3, mid_y + 3),
                                 (0, 0, 0), -1)
                    
                    cv2.putText(image, text, (mid_x - tw//2, mid_y),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 255), 2)
        
        # 키포인트
        for kp in keypoints.values():
            cv2.circle(image, (kp['x'], kp['y']), 6, (0,255,255), -1)
            cv2.circle(image, (kp['x'], kp['y']), 8, (255,255,255), 2)
        
        # 무릎 각도
        for side in ['left', 'right']:
            if f'{side}_knee' in keypoints and analysis and f'knee_{side}' in analysis:
                k = keypoints[f'{side}_knee']
                angle = analysis[f'knee_{side}']
                cv2.putText(image, f"{angle:.0f}°", (k['x']+15, k['y']),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255,255,0), 2)
        
        # 분석 패널
        if analysis and analysis['checks']:
            h, w = image.shape[:2]
            panel_h = 40 + len(analysis['checks']) * 25
            
            overlay = image.copy()
            cv2.rectangle(overlay, (10, h-panel_h-10), (400, h-10), (0,0,0), -1)
            cv2.addWeighted(overlay, 0.7, image, 0.3, 0, image)
            
            cv2.putText(image, "Form Check", (20, h-panel_h+5),
                       cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,0), 2)
            
            for i, check in enumerate(analysis['checks']):
                color = (0,255,0) if "✓" in check else (0,165,255)
                cv2.putText(image, check, (20, h-panel_h+30+i*25),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.5, color, 2)
        
        # 거리 패널 (우측)
        if show_distances and distances:
            w = image.shape[1]
            panel_items = [
                ('어깨 너비', 'shoulder_width'),
                ('왼팔 상완', 'left_upper_arm'),
                ('왼팔 전완', 'left_forearm'),
                ('왼쪽 허벅지', 'left_thigh'),
                ('왼쪽 종아리', 'left_shin'),
                ('골반 너비', 'hip_width'),
            ]
            
            available = [p for p in panel_items if p[1] in distances]
            if available:
                panel_h = 40 + len(available) * 25
                
                overlay = image.copy()
                cv2.rectangle(overlay, (w-280, 120), (w-10, 120+panel_h), (0,0,0), -1)
                cv2.addWeighted(overlay, 0.7, image, 0.3, 0, overlay)
                
                cv2.putText(overlay, "Segment Lengths", (w-270, 145),
                           cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255,255,0), 2)
                
                y_offset = 170
                for label, key in available:
                    dist_cm = distances[key] * 100
                    text = f"{label}: {dist_cm:.1f}cm"
                    cv2.putText(overlay, text, (w-265, y_offset),
                               cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,255), 2)
                    y_offset += 25
                
                image[:] = overlay
        
        return image
    
    def calc_fps(self):
        t = time.time()
        dt = t - self.last_time
        if dt < 0.001:
            return np.mean(self.fps_queue) if self.fps_queue else 0
        fps = 1.0 / dt
        self.last_time = t
        self.fps_queue.append(fps)
        return np.mean(self.fps_queue)
    
    def draw_ui(self, image, fps, show_hands, show_pose, show_dist, n_hands):
        h, w = image.shape[:2]
        
        overlay = image.copy()
        cv2.rectangle(overlay, (0,0), (w,100), (0,0,0), -1)
        cv2.addWeighted(overlay, 0.4, image, 0.6, 0, image)
        
        fps_txt = f"FPS: {fps:.1f}"
        if self.use_cuda:
            fps_txt += " (CUDA)"
        cv2.putText(image, fps_txt, (10,30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0,255,0), 2)
        
        cv2.putText(image, f"Hands: {'ON' if show_hands else 'OFF'} ({n_hands})",
                   (10,60), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                   (0,255,0) if show_hands else (100,100,100), 2)
        
        cv2.putText(image, f"Pose: {'ON' if show_pose else 'OFF'}",
                   (250,60), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                   (0,255,0) if show_pose else (100,100,100), 2)
        
        cv2.putText(image, f"Distance: {'ON' if show_dist else 'OFF'}",
                   (10,85), cv2.FONT_HERSHEY_SIMPLEX, 0.6,
                   (0,255,0) if show_dist else (100,100,100), 2)
        
        cv2.rectangle(image, (0,h-35), (w,h), (0,0,0), -1)
        cv2.putText(image, "q:Quit | h:Hands | p:Pose | m:Distance | d:Depth",
                   (10,h-12), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255,255,0), 1)
        
        return image
    
    def run(self):
        print("="*60)
        print("피트니스 자세 분석 + 정확한 3D 거리 측정")
        print("="*60)
        print("q:종료 | h:손 | p:포즈 | m:거리 | d:Depth")
        print("="*60 + "\n")
        
        show_hands, show_pose, show_depth, show_dist = True, True, False, True
        self.last_time = time.time()
        
        try:
            while True:
                frames = self.pipeline.wait_for_frames()
                aligned = self.align.process(frames)
                
                depth_frame = aligned.get_depth_frame()
                color_frame = aligned.get_color_frame()
                
                if not depth_frame or not color_frame:
                    continue
                
                color = np.asanyarray(color_frame.get_data())
                depth = np.asanyarray(depth_frame.get_data())
                
                hands_data = []
                if show_hands:
                    hands_data = self.detect_hands(color, depth_frame)
                    if hands_data:
                        color = self.draw_hands(color, hands_data)
                
                if show_pose:
                    keypoints = self.detect_pose(color, depth_frame)
                    if keypoints:
                        analysis = self.analyze_form(keypoints)
                        color = self.draw_pose(color, keypoints, analysis, show_dist)
                
                fps = self.calc_fps()
                color = self.draw_ui(color, fps, show_hands, show_pose, show_dist, len(hands_data))
                
                cv2.imshow('Fitness Tracker', color)
                
                if show_depth:
                    depth_color = cv2.applyColorMap(
                        cv2.convertScaleAbs(depth, alpha=0.03),
                        cv2.COLORMAP_JET
                    )
                    cv2.imshow('Depth', depth_color)
                
                key = cv2.waitKey(1) & 0xFF
                if key == ord('q'):
                    break
                elif key == ord('h'):
                    show_hands = not show_hands
                elif key == ord('p'):
                    show_pose = not show_pose
                elif key == ord('m'):
                    show_dist = not show_dist
                elif key == ord('d'):
                    show_depth = not show_depth
                    if not show_depth:
                        cv2.destroyWindow('Depth')
                
        except KeyboardInterrupt:
            print("\n중지")
        finally:
            self.hands.close()
            self.pipeline.stop()
            cv2.destroyAllWindows()

def main():
    try:
        tracker = FitnessPoseTracker()
        tracker.run()
    except Exception as e:
        print(f"\n실패: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()