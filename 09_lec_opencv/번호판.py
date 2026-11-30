# pip install easyocr  huggingface_hub
# https://github.com/MuhammadMoinFaisal/Computervisionprojects/tree/main/ANPR_YOLOv10/weights

import cv2
from ultralytics import YOLO
import matplotlib.pyplot as plt
import easyocr
from huggingface_hub import hf_hub_download


#학습된 YOLO 번호판 검출 모델 경로
#model = YOLO("best.pt")

# Hugging Face에 공개된 번호판 전용 프리트레인 모델 로드
try:
    print("⏳ 허깅페이스에서 번호판 탐지 모델 다운로드 중...")
    weights_path = hf_hub_download(
        repo_id="Koushim/yolov8-license-plate-detection",
        filename="best.pt",  # 리포지토리 내부의 가중치 파일명
    )
    print(f"✅ 모델 다운로드 완료: {weights_path}")
except Exception as e:
    print(f"다운로드 실패, 대안 모델로 시도합니다. 사유: {e}")
    weights_path = hf_hub_download(
        repo_id="love671/yolov8-license-plate-detection",
        filename="best.pt"
    )

model = YOLO(weights_path)

# 한국어(ko)와 영어(en) 인식을 위한 EasyOCR reader 초기화
reader = easyocr.Reader(["ko", "en"], gpu=True)  # GPU가 없다면 gpu=False

# 2. 이미지 로드
#image_path = "./Resources/Photos/car1.jpg"  # 분석할 자동차 이미지 경로
image_path = "./Resources/car/carImage1.png"

image = cv2.imread(image_path)
orig_image = image.copy()

# 3. YOLO를 통한 번호판 영역 검출
results = model(image)

# 4. 검출된 번호판 순회 및 OCR 수행
for result in results:
    boxes = result.boxes
    for box in boxes:
        # Bounding Box 좌표 추출 (좌상단 x1, y1, 우하단 x2, y2)
        x1, y1, x2, y2 = map(int, box.xyxy[0])
        confidence = box.conf[0].item()  # 신뢰도 점수

        # 신뢰도가 일정 수준(예: 50%) 이상인 것만 처리
        if confidence > 0.5:
            # 5. 번호판 영역 크롭 (Crop)
            cropped_plate = orig_image[y1:y2, x1:x2]

            # (선택) OCR 인식률을 높이기 위한 이미지 전처리 (흑백 전환 등)
            gray_plate = cv2.cvtColor(cropped_plate, cv2.COLOR_BGR2GRAY)

            # 6. EasyOCR로 번호판 텍스트 읽기
            ocr_results = reader.readtext(gray_plate)

            plate_text = ""
            for ocr_res in ocr_results:
                # text_box, text, text_confidence 분리
                _, text, text_conf = ocr_res
                # 공백 제거 후 텍스트 결합
                plate_text += text.replace(" ", "")

            print(
                f"검출된 번호판 위치: [{x1}, {y1}, {x2}, {y2}] (신뢰도: {confidence:.2f})"
            )
            print(f"인식된 번호판 문자: {plate_text}\n")

            # 7. 원본 이미지에 결과 시각화 (시각 확인용)
            cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 0), 3)
            cv2.putText(
                image,
                plate_text,
                (x1, y1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.9,
                (0, 255, 0),
                2,
            )

# 8. 최종 결과 이미지 저장 또는 출력
cv2.imwrite("result_output.jpg", image)
# 로컬 환경인 경우 창을 열어 확인 가능
rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

# 시각화 창 크기 설정 (가로 10인치, 세로 8인치)
plt.figure(figsize=(10, 8))

# 이미지 출력 및 축(Axis) 숨기기
plt.imshow(rgb_image)
plt.axis('off')

# 제목 설정 및 출력
plt.title("YOLO Result", fontsize=14)
plt.show()
