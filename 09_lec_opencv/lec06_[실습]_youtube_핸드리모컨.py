# https://developers.google.com/edge/mediapipe/solutions/vision/hand_landmarker#models
# pip install mediapipe==0.10.9

import time
import cv2
import mediapipe as mp
from mediapipe.tasks import python
from mediapipe.tasks.python import vision
import pyautogui    # 파이썬으로 마우스, 키보드 자동 제어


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

# 3. webcam 열기
#cap = cv2.VideoCapture(0)
cap = cv2.VideoCapture(0, cv2.CAP_DSHOW)

if not cap.isOpened():
  print("웹캠 카메라 인터페이스를 열 수 없습니다.")
  exit()

# 무한 중복 연타를 제어하기 위한 타임 디바운싱 버퍼 세팅
last_action_time = 0
cooldown_interval = 2.0


print("=" * 60)
print("[동기화 버그 해결 완료] 웹캠 제어 리모컨이 활성화되었습니다.")
print("종료하려면 카메라 화면 창을 선택한 뒤 키보드 'q'를 누르세요.")
print("=" * 60)

while cap.isOpened():
    ret, frame = cap.read()
    if not ret:
        break

    # 거울 모드 화면 좌우 반전
    frame = cv2.flip(frame, 1)      # 1 좌우 0 상하
    h, w, c = frame.shape

    # OpenCV의 BGR 컬러를 MediaPipe 전용 RGB 이미지 객체로 변환
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_frame)

    # [동기식 직격 처리] 단조 증가하는 밀리초(ms) 타임스탬프와 함께 프레임 연산
    timestamp_ms = int(time.perf_counter() * 1000)
    results = detector.detect_for_video(mp_image, timestamp_ms)      # --- 인터벌 타임 잠깐 멈추는 동안 프레임 디텍팅

    current_time = time.time()

    # 카메라 화면에 손이 포착되었을 때 루프 가동
    if results.hand_landmarks:
        for hand_landmarks in results.hand_landmarks:
            # 21개 관절의 픽셀 좌표 계산
            points = [(int(lm.x * w), int(lm.y * h)) for lm in hand_landmarks]

            # 뼈대 스켈레톤 라인 실시간 드로잉 (선: 빨간색 / 점: 초록색)
            for start_idx, end_idx in HAND_CONNECTIONS:
                cv2.line(frame, points[start_idx], points[end_idx], (0, 0, 255), 2)
            for x, y in points:
                cv2.circle(frame, (x, y), 3, (0, 255, 0), -1)

            # 21개 관절의 상대 비율 좌표 (0.0 ~ 1.0)
            # 거리에 따라 좌표가 달라지는거 대비 비율로 전환
            p = [(lm.x, lm.y) for lm in hand_landmarks]

            if len(p) > 0 and (current_time - last_action_time > cooldown_interval):
                # --- 5개 손가락 각각의 펴짐 유무 체크 (1: 펴짐, 0: 접힘) ---
                thumb = 1 if p[4][0]   < p[3][0] else 0   # 엄지 (거울모드 기준)
                index = 1 if p[8][1]   < p[6][1] else 0   # 검지
                middle = 1 if p[12][1] < p[10][1] else 0  # 중지
                ring = 1 if p[16][1]   < p[14][1] else 0  # 약지
                pinky = 1 if p[20][1]  < p[18][1] else 0  # 새끼


# ------------------- 여기까지 동일 -----------------------------


                # ────────── [4대 손동작 핵심 제어 알고리즘] ──────────

                # ① 손바닥 펴기 ➔ 재생/일시정지
                if index == 1 and middle == 1 and ring == 1 and pinky == 1:
                    print("▶ [손바닥 펴기] 재생/일시정지 명령 전송")
                    pyautogui.press("playpause")
                    last_action_time = current_time

                # ② 주먹 쥐기 ➔ 스톱
                elif index == 0 and middle == 0 and ring == 0 and pinky == 0 and thumb == 0:
                    print("X [주먹 쥐기] 정지 명령 전송")
                    pyautogui.press("playpause")
                    last_action_time = current_time

                # ③ 권총 모양 엄지 왼쪽 ➔ 뒤로 이동                                  # 엄지(0~4)가 검지(6~)보다 앞에 있으면 == 엄지 왼쪽
                elif index == 1 and middle == 0 and ring == 0 and pinky == 0 and p[4][0] < p[6][0]:
                    print("◀◀ [권총모양 엄지 왼쪽] 이전 영상/뒤로 이동 명령 전송")
                    screen_w, screen_h = pyautogui.size()
                    pyautogui.click(screen_w // 2, screen_h // 2)
                    pyautogui.hotkey("shift", "p")
                    last_action_time = current_time

                # ④ 권총 모양 엄지 오른쪽 ➔ 앞으로 이동                               # 엄지(0~4)가 검지(6~)보다 뒤에 있으면 == 엄지 오른쪽
                elif index == 1 and middle == 0 and ring == 0 and pinky == 0 and p[4][0] > p[6][0]:
                    print("▶▶ [권총모양 엄지 오른쪽] 다음 영상/앞으로 이동 명령 전송")
                    screen_w, screen_h = pyautogui.size()
                    pyautogui.click(screen_w // 2, screen_h // 2)
                    pyautogui.hotkey("shift", "n")
                    last_action_time = current_time

    cv2.imshow("Hand Skeleton Remote Controller", frame)
    if cv2.waitKey(1) & 0xFF == ord('q'):
        break

cap.release()
cv2.destroyAllWindows()
detector.close()
print("시스템이 안전하게 종료되었습니다.")

