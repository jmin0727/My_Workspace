# https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task
# pip install mediapipe

import time
import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import pyautogui      # 파이썬으로 마우스, 키보드 자동 제어

# 1. 최신 MediaPipe 필수 모델 파일(.task) 경로 설정
model_path = "./hand_landmarker.task"

# 2. 실시간 비디오 스트림용 HandLandmarker 초기화 (RunningMode.VIDEO)
base_options = python.BaseOptions(model_asset_path=model_path)
options = vision.HandLandmarkerOptions(
    base_options=base_options,
    running_mode=vision.RunningMode.VIDEO,
    num_hands=1,  # 한 손만 정밀 제어
    min_hand_detection_confidence=0.6,
    min_tracking_confidence=0.6,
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


#cap = cv2.VideoCapture(0)
cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

if not cap.isOpened():
  print("웹캠 카메라 인터페이스를 열 수 없습니다.")
  exit()

# 무한 중복 연타를 제어하기 위한 타임 디바운싱 버퍼 세팅
last_action_time = 0
cooldown_interval = 2.0

print("=" * 60)
print(" [최신 MediaPipe Tasks 적용 완료] 웹캠 제어 리모컨이 활성화되었습니다.")
print(" 종료하려면 카메라 화면 창을 선택한 뒤 키보드 'q'를 누르세요.")
print("=" * 60)

while cap.isOpened():
  ret, frame = cap.read()
  if not ret:
    break

  # 거울 모드 화면 좌우 반전
  frame = cv2.flip(frame, 1)
  h, w, c = frame.shape

  # OpenCV의 BGR 컬러를 MediaPipe 전용 RGB 이미지 객체로 변환
  rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
  mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)

  # 3. VIDEO 모드용 밀리초(ms) 단위 타임스탬프 생성 및 손 탐지 실행
  frame_timestamp_ms = int(time.time() * 1000)
  results = detector.detect_for_video(mp_image, frame_timestamp_ms)

  current_time = time.time()

  # 카메라 화면에 손이 포착되었을 때 루프 가동
  if results.hand_landmarks:
    for hand_landmarks in results.hand_landmarks:
      # 뼈대 스켈레톤 라인 실시간 드로잉 (점: 초록색 / 선: 빨간색)
      points = []
      for lm in hand_landmarks:
        cx, cy = int(lm.x * w), int(lm.y * h)
        points.append((cx, cy))

      for start_idx, end_idx in HAND_CONNECTIONS:
        cv2.line(frame, points[start_idx], points[end_idx], (0, 0, 255), 2)

      for cx, cy in points:
        cv2.circle(frame, (cx, cy), 3, (0, 255, 0), -1)

      # 21개 관절의 상대 비율 좌표 리스트 생성
      p = [(lm.x, lm.y) for lm in hand_landmarks]

      if len(p) > 0 and (current_time - last_action_time > cooldown_interval):
        # --- 5개 손가락 각각의 펴짐 유무 체크 (1: 펴짐, 0: 접힘) ---
        thumb = 1 if p[4][0] < p[3][0] else 0  # 엄지 (거울모드 기준)
        index = 1 if p[8][1] < p[6][1] else 0  # 검지
        middle = 1 if p[12][1] < p[10][1] else 0  # 중지
        ring = 1 if p[16][1] < p[14][1] else 0  # 약지
        pinky = 1 if p[20][1] < p[18][1] else 0  # 새끼


# ------------------- 여기까지 동일 -----------------------------


        # ────────── [파워포인트 전용 매크로 제어 알고리즘] ──────────

        # ① 손바닥 펴기 ➔ 전체화면 슬라이드 쇼 시작 (F5)
        if index == 1 and middle == 1 and ring == 1 and pinky == 1:
          print("▶ [손바닥 펴기] 슬라이드 쇼 시작 (F5)")
          pyautogui.press("f5")
          last_action_time = current_time

        # ② 주먹 쥐기 ➔ 슬라이드 쇼 종료 (ESC)
        elif index == 0 and middle == 0 and ring == 0 and pinky == 0 and thumb == 0:
          print("X [주먹 쥐기] 슬라이드 쇼 종료 (ESC)")
          pyautogui.press("esc")
          last_action_time = current_time

        # ③ 권총 모양 엄지 왼쪽 ➔ 이전 슬라이드로 이동 (Left)
        elif index == 1 and middle == 0 and ring == 0 and pinky == 0 and p[4][0] < p[6][0]:
          print("◀◀ [권총모양 엄지 왼쪽] 이전 슬라이드로 이동 (Left)")
          pyautogui.press("left")
          last_action_time = current_time

        # ④ 권총 모양 엄지 오른쪽 ➔ 다음 슬라이드로 이동 (Right)
        # elif index == 1 and middle == 0 and ring == 0 and pinky == 0 and p[4][0] > p[6][0]:

        # ④ 검지/중지 브이 모양 ➔ 다음 슬라이드로 이동
        elif index == 1 and middle == 1 and ring == 0 and pinky == 0:
          print("▶▶ [검지중지 브이 모양] 다음 슬라이드로 이동 (Right)")
          pyautogui.press("right")
          last_action_time = current_time

  # 4. 안전한 OpenCV 윈도우 출력창 구동
  cv2.imshow("Hand Skeleton Remote Controller", frame)
  if cv2.waitKey(1) & 0xFF == ord("q"):
    break

cap.release()
cv2.destroyAllWindows()
detector.close()
print("시스템이 안전하게 종료되었습니다.")