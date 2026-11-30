# pip install easyocr  huggingface_hub
# https://github.com/MuhammadMoinFaisal/Computervisionprojects/tree/main/ANPR_YOLOv10/weights

# pip install easyocr huggingface_hub ultralytics matplotlib opencv-python

import cv2
import easyocr
from ultralytics import YOLO
from huggingface_hub import hf_hub_download
import matplotlib.pyplot as plt

# 1. Hugging Face에 공개된 번호판 전용 프리트레인 모델 로드
try:
    print("허깅페이스에서 번호판 탐지 모델 다운로드 중...")
    weights_path = hf_hub_download(
        repo_id="Koushim/yolov8-license-plate-detection",
        filename="best.pt",  # 리포지토리 내부의 가중치 파일명
    )
    print(f"모델 다운로드 완료: {weights_path}")
except Exception as e:
    print(f"다운로드 실패, 대안 모델로 시도합니다. 사유: {e}")
    weights_path = hf_hub_download(
        repo_id="love671/yolov8-license-plate-detection",
        filename="best.pt"
    )

model = YOLO(weights_path)
# 한국어(ko)와 영어(en) 인식을 위한 EasyOCR reader 초기화
reader = easyocr.Reader(["ko", "en"], gpu=True)  # GPU가 없다면 gpu=False

# 2. 다운로드받은 .mp4 동영상 파일 경로 지정
video_path = "./Resources/car/carLicence4.mp4"
cap = cv2.VideoCapture(video_path)

if not cap.isOpened():
    print("❌ 동영상 파일을 열 수 없습니다. 경로를 확인하세요.")
    exit()

# 실시간 시각화를 위한 Matplotlib 설정
plt.ion()
fig, ax = plt.subplots(figsize=(10, 6))

while cap.isOpened():
    ret, frame = cap.read()
    if not ret:
        break

    orig_frame = frame.copy()
    results = model(frame, verbose=False)

    for result in results:
        for box in result.boxes:
            # 2차원 텐서 에러 방지를 위해 인덱싱 사용
            x1, y1, x2, y2 = map(int, box.xyxy[0])
            conf = box.conf.item()

            if conf > 0.4:
                # 3. 안전하게 영역을 크롭하여 글자 추출 (OCR)
                cropped = orig_frame[y1:y2, x1:x2]

                if cropped.size > 0:  # 크롭 영역이 유효한 경우만
                    # --- [이진화 및 크기 확대 전처리 영역 시작] ---
                    # A. 흑백 이미지로 변환
                    gray_plate = cv2.cvtColor(cropped, cv2.COLOR_BGR2GRAY)

                    # B. 이미지 해상도 확보를 위해 강제로 2배 확대 (Cubic 보간법 사용)
                    gray_plate = cv2.resize(gray_plate, None, fx=2.0, fy=2.0, interpolation=cv2.INTER_CUBIC)

                    # C. 적응형 이진화 적용 (배경은 하얗게, 글씨는 검게 강조하여 노이즈 제거)
                    processed_plate = cv2.adaptiveThreshold(
                        gray_plate, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2
                    )
                    # --- [이진화 및 크기 확대 전처리 영역 끝] ---

                    # 전처리된 이미지(processed_plate)를 EasyOCR에 전달
                    ocr_results = reader.readtext(processed_plate)

                    # 결합된 텍스트 초기화
                    plate_text = ""
                    for ocr_res in ocr_results:
                        _, text, text_conf = ocr_res
                        plate_text += text.replace(" ", "")

                    # 4. 텍스트가 비어있지 않다면 화면에 텍스트 라벨 그리기
                    if plate_text.strip() == "":
                        plate_text = f"Plate ({conf:.2f})"

                    # OpenCV 바운딩 박스 및 라벨 쓰기
                    cv2.rectangle(frame, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    cv2.putText(
                        frame,
                        plate_text,
                        (x1, y1 - 10),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 255, 0),
                        2,
                    )

    # 5. BGR을 RGB로 변환하여 Matplotlib로 동적 업데이트
    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    ax.clear()
    ax.imshow(rgb_frame)
    ax.axis("off")
    plt.draw()
    plt.pause(0.001)

cap.release()
plt.ioff()
plt.show()
