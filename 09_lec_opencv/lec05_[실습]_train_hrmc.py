import os
import cv2
import pyautogui
import time
from ultralytics import YOLO

# 1. [경로 초기화] 학습할 때 이사했던 디렉토리를 원래 lec_opencv 기준으로 복귀시킵니다.
os.chdir(r"C:\IT\opencv-course")
print(f"현재 주피터 실행 기준점: {os.getcwd()}")

# 2. 가장 성적이 좋았던 10번 결과 폴더의 'best.pt' 가중치 경로 지정
model_path = r"best.pt"
model = YOLO(model_path)

# 3. 웹캠 스트림 활성화 (0번은 기본 카메라)
cap = cv2.VideoCapture(0)

if not cap.isOpened():
    raise FileNotFoundError("❌ 웹캠을 열 수 없습니다. 카메라 연결 상태를 확인해 주세요.")

# 실시간 제어 중 무한 중복 연타를 방지하기 위한 쿨다운 버퍼 세팅
last_action_time = 0
cooldown_interval = 2.0  # 한 번 명령을 날리면 2초간 대기

print("\n" + "=" * 50)
print("손동작 뮤직 리모컨이 활성화되었습니다!")
print("유튜브, 멜론, 스포티파이 등을 켜고 카메라 앞에서 제어해 보세요.")
print("종료하려면 웹캠 화면 창을 클릭한 뒤 키보드 'q'를 누르세요.")
print("=" * 50 + "\n")

try:
    while cap.isOpened():
        ret, frame = cap.read()
        if not ret:
            break

        # 거울 모드 화면 반전 (내 손 움직임과 시각적 동기화)
        frame = cv2.flip(frame, 1)

        # 4. 실시간 프레임 추론 수행 (conf=0.75로 타이트하게 오작동 제어)
        results = model.predict(source=frame, conf=0.50, verbose=False)

        # 예측 박스 레이아웃 입히기
        annotated_frame = results[0].plot()

        current_time = time.time()

        # 화면에 손동작이 감지되었을 때 작동
        if len(results[0].boxes) > 0:
            # 신뢰도가 가장 높은 첫 번째 물체 추출
            best_box = results[0].boxes[0]
            cls_id = int(best_box.cls[0])
            conf = float(best_box.conf[0])

            # 검출된 영문 라벨 이름 확인
            class_name = model.names[cls_id]

            # 쿨다운 제한 시간이 경과했을 때만 단축키 전송
            if current_time - last_action_time > cooldown_interval:

                # --- [ 데이터셋 영문 라벨 기준 단축키 매핑] ---
                # if class_name == "Stop":
                #     print(f"[손바닥펴기 정지] {conf * 100:.1f}%")
                #     pyautogui.press("mediastop")
                #     last_action_time = current_time
                #
                # elif class_name == "Play":
                #     print(f"️ [집게손가락 하나만 위로 플레이] {conf * 100:.1f}%")
                #     pyautogui.press("playpause")
                #     last_action_time = current_time
                #
                # elif class_name == "Left":
                #     print(f" [엄지손가락으로 왼쪽 가리키기 - 이전곡 / 뒤로가기 감지] {conf * 100:.1f}%")
                #     pyautogui.press("mediaprevtrack")
                #     last_action_time = current_time
                #
                # elif class_name == "Right":
                #     print(f" [엄지손가락으로 오른쪽 가리키기 다음곡 / 앞으로가기 감지] {conf * 100:.1f}%")
                #     pyautogui.press("medianexttrack")
                #     last_action_time = current_time

                # 1) 정지 기능 (Stop)
                if class_name == "Stop":
                    print(f"X [정지 신호 감지] {conf * 100:.1f}%")
                    # Ctrl+S 대신, 시스템 전체에 '일시정지/재생' 신호를 토글로 보냅니다.
                    # 윈도우 미디어 플레이어의 내부 포커스 버그를 완벽하게 우회합니다.
                    pyautogui.press("playpause")
                    last_action_time = current_time

                elif class_name in ["Play", "Thumbs up", "Up"]:
                    print(f"▶ [재생/일시정지 신호 감지] 감지라벨:({class_name}) {conf * 100:.1f}%")
                    pyautogui.press("playpause")  # 동일하게 playpause 키를 주입합니다.
                    last_action_time = current_time

                elif class_name == "Left":
                    print(f"◀◀ [이전 곡 신호 감지] {conf * 100:.1f}%")
                    pyautogui.press("mediaprevtrack")  # 윈도우 하드웨어 이전곡 키
                    last_action_time = current_time

                elif class_name == "Right":
                    print(f"▶▶ [다음 곡 신호 감지] {conf * 100:.1f}%")
                    pyautogui.press("medianexttrack")  # 윈도우 하드웨어 다음곡 키
                    last_action_time = current_time

        # 5. 주피터 먹통 방지용 OpenCV 로컬 윈도우 창 렌더링
        cv2.imshow("Hand Gesture Music Remote Controller", annotated_frame)
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

except Exception as e:
    print(f" 구동 중 에러 발생: {e}")

finally:
    # 메모리 버퍼 해제 및 창 닫기 (커널 멈춤 원천 방지)
    cap.release()
    cv2.destroyAllWindows()
    print("\n웹캠 스트림 및 리모컨 인스턴스가 안전하게 종료되었습니다.")