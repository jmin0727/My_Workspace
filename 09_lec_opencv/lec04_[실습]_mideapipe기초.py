# https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task

import os
import urllib.request
import cv2
import time
from ultralytics import YOLO
import pyautogui as pag   # 파이썬으로 마우스, 키보드 자동 제어
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

# 1. 최신 MediaPipe 필수 모델 파일(.task) 자동 다운로드
model_path = "./hand_landmarker.task"


# 2. HandLandmarker 옵션 및 탐지기 생성
base_options = python.BaseOptions(model_asset_path=model_path)
options = vision.HandLandmarkerOptions(
    base_options=base_options,
    running_mode=vision.RunningMode.IMAGE,
    num_hands=2,
    min_hand_detection_confidence=0.5
)
detector = vision.HandLandmarker.create_from_options(options)

# 손 관절 21개 연결선 정의
HAND_CONNECTIONS = [
    (0, 1), (1, 2), (2, 3), (3, 4),        # 엄지
    (0, 5), (5, 6), (6, 7), (7, 8),        # 검지
    (5, 9), (9, 10), (10, 11), (11, 12),   # 중지
    (9, 13), (13, 14), (14, 15), (15, 16), # 약지
    (13, 17), (17, 18), (18, 19), (19, 20),# 소지
    (0, 17)                                # 손바닥 외곽
]

# 3. 이미지 불러오기 및 MediaPipe 전용 이미지 변환
img = cv2.imread("./Resources/Photos/hand3.jpg")
if img is None:
    raise FileNotFoundError("이미지 찾기 실패")

img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=img_rgb)

# 4. 손 탐지 실행
detection_result = detector.detect(mp_image)

if detection_result.hand_landmarks:
    h, w, c = img.shape

    for hand_idx, hand_landmarks in enumerate(detection_result.hand_landmarks):
        print(f"\n손 번호: {hand_idx}")

        # 픽셀 좌표 계산 및 출력
        points = []
        for idx, landmark in enumerate(hand_landmarks):
            x = int(landmark.x * w)
            y = int(landmark.y * h)
            z = landmark.z
            points.append((x, y))
            print(f"관절 번호: {idx:2d} X: {x:4d} Y: {y:4d} Z: {z:.4f}")

        # 관절 연결선 그리기
        for start_idx, end_idx in HAND_CONNECTIONS:
            cv2.line(img, points[start_idx], points[end_idx], (0, 255, 0), 2)

        # 관절 점 그리기
        for x, y in points:
            cv2.circle(img, (x, y), 5, (0, 0, 255), -1)
else:
    print("손을 찾을 수 없습니다.")


cv2.imshow("MediaPipe Hand Detection", img)
cv2.waitKey(0)
cv2.destroyAllWindows()
detector.close()


