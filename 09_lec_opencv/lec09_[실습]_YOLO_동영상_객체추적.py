import cv2
from ultralytics import YOLO
import matplotlib.pyplot as plt
import easyocr
from huggingface_hub import hf_hub_download
import requests
import os
import matplotlib.pyplot as plt

import warnings
warnings.filterwarnings('ignore')
from tqdm import TqdmWarning
warnings.filterwarnings('ignore', category=TqdmWarning)

# ----------- 한글처리/그리드
plt.rcParams['font.family']= 'Malgun Gothic'
plt.rcParams['axes.unicode_minus'] = False

# ----------- opencv 한글 폰트 처리
from PIL import ImageFont, ImageDraw, Image
font_path = "malgun.ttf"
font = ImageFont.truetype(font_path, 25)


# ====================================================================================================

model = YOLO("./lec_model/Koushim_yolov8_license_best.pt")
reader = easyocr.Reader(["en"], gpu=True)

# ====================================================================================================

video_path = "./Resources/car/carLicence4.mp4"
capture = cv2.VideoCapture(video_path)

if not capture.isOpened():
    print("동영상 열기 실패")
    exit()

while capture.isOpened():
    isTrue, frame = capture.read()
    if not isTrue:
        break

    cp_frame = frame.copy()
    # cv2.imshow('Video', orig_frame)      # ------- 미리보기

    results = model(cp_frame, verbose=False)

    # ------------------------------------------------------------------------------------------
    for res in results:
        for box in res.boxes:
            x_min, y_min, x_max, y_max = map(int, box.xyxy.tolist()[0])
            conf = float(box.conf[0])
            cls_id = int(box.cls[0])
            cls_name = model.names[cls_id]
            print(box)
            print('--------------------------------')
            print(f'객체명 : {cls_name} \t 신뢰도 : {conf:.4f} \t 좌표 : {x_min:.1f}, {y_min:.1f}, {x_max:.1f}, {y_max:.1f}')

            car_number = "인식불가"

            # OCR :: 신뢰도가 50% 이상인 것만 처리
            if conf > 0.5:
                # 바운딩박스 영역만 잘라내기
                cropped_plate = cp_frame[y_min:y_max, x_min:x_max]

                # 잘라낸 이미지가 비어있지 않을 때만 진행 (좌표가 이상하면 size=0이 될 수 있음)
                if cropped_plate.size > 0:
                    # 1. 번호판 주변 여백 추가
                    h, w = cropped_plate.shape[:2]
                    pad_x = int(w * 0.05)
                    pad_y = int(h * 0.15)

                    # 넓힌 좌표가 이미지 밖으로 나가지 않도록 max/min으로 범위 제한
                    x1 = max(0, x_min - pad_x)
                    y1 = max(0, y_min - pad_y)
                    x2 = min(cp_frame.shape[1], x_max + pad_x)
                    y2 = min(cp_frame.shape[0], y_max + pad_y)

                    # 여백 포함해서 다시 자르기
                    plate = cp_frame[y1:y2, x1:x2]

                    # 2. 번호판 3배 확대
                    plate = cv2.resize(plate, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)

                    # 3. 대비 개선 이미지 추가 생성
                    # 이진화
                    gray = cv2.cvtColor(plate, cv2.COLOR_BGR2GRAY)

                    # CLAHE : 이미지를 작은 구역(8x8)으로 나눠 구역별로 명암 대비를 높이는 기법
                    # - 그림자·역광 등으로 어두운 번호판의 글자를 또렷하게 만듦
                    # - clipLimit : 대비를 얼마나 강하게 높일지 (너무 크면 노이즈 증가)
                    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
                    enhanced = clahe.apply(gray)

                    # 4. 원본과 대비 개선 이미지 각각 OCR
                    results1 = reader.readtext(plate, allowlist='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                                               detail=1, paragraph=False, decoder='beamsearch', mag_ratio=2.0,
                                               canvas_size=2560)

                    results2 = reader.readtext(enhanced, allowlist='ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789',
                                               detail=1, paragraph=False, decoder='beamsearch', mag_ratio=2.0,
                                               canvas_size=2560)

                    # 5. OCR 결과 확인
                    print("원본 OCR:", results1)
                    print("보정 OCR:", results2)

                    # 6. 신뢰도가 가장 높은 결과 선택
                    candidates = []

                    for result in results1 + results2:                      # 두 결과 리스트를 이어붙여 하나씩 확인
                        text_value = result[1].replace(" ", "").upper()     # result[1] = 인식된 글자 → 공백 제거, 대문자 변환
                        ocr_conf = result[2]                                # result[2] = OCR 신뢰도

                        if text_value:
                            candidates.append((text_value, ocr_conf))       # 빈 문자열이 아니면 후보에 추가


                    # 후보가 하나라도 있으면 신뢰도(x[1]) 기준 최댓값을 최종 번호로 선택
                    if candidates:
                        best = max(candidates, key=lambda x: x[1])
                        car_number = best[0]

                        print("최종 번호판:", car_number)
                        print("OCR 신뢰도:", best[1])
    # ------------------------------------------------------------------------------------------

            # 바운딩 박스 그리기
            box_color = (255, 0, 0)
            cv2.rectangle(frame, (x_min, y_min), (x_max, y_max), box_color, 6)

            # 라벨 배경 박스 및 흰색 텍스트 그리기
            label = f'차량번호 : {car_number}  신뢰도 : {conf:.4f}'
            (text_w, text_h), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.8, 2)
            cv2.rectangle(frame, (x_min, y_min - text_h - 12), (x_min + text_w + 12, y_min), box_color, -1)
            cv2.putText(frame, label, (x_min + 2, y_min - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)

    rgb_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    # 결과 시각화(matplot)
    cv2.imshow('Video', frame)
    if cv2.waitKey(20) & 0xFF == ord('d'):
        break

capture.release()
cv2.destroyAllWindows()