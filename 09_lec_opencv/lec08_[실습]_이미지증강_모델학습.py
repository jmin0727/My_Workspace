# https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/latest/face_landmarker.task

# 객체감지 ----------------
from ultralytics import YOLO        # --- xyxy + 80라벨(모델) + [바운딩박스]
import mediapipe as mp              # --- xyxy 478개 + N개 라벨 학습(모델) + 바운딩박스(내가직접)
from mediapipe.tasks import python
from mediapipe.tasks.python import vision

# ML 학습 ----------------
from sklearn.model_selection import train_test_split
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, confusion_matrix

# 시각화 ----------------
import cv2                          # --- 바운딩박스
import matplotlib.pyplot as plt     # --- 그리드 사진 출력
import numpy as np
import os


# 향후 과제 ::
# 1) 사진 다양화
# 2) ML >> DL(CNN) 변경 : ex) MobileNet 전이학습


# =============================================================================================
# =============================================================================================

# 1. 최신 MediaPipe 필수 모델 파일(.task) 자동 다운로드
model_path = "./face_landmarker.task"

# 2. FaceLandmarker 옵션 및 탐지기 생성
BaseOptions = mp.tasks.BaseOptions
FaceLandmarker = mp.tasks.vision.FaceLandmarker
FaceLandmarkerOptions = mp.tasks.vision.FaceLandmarkerOptions
VisionRunningMode = mp.tasks.vision.RunningMode

options = FaceLandmarkerOptions(
    base_options=BaseOptions(model_asset_path=model_path),
    running_mode=VisionRunningMode.IMAGE,
    num_faces=1,
    output_face_blendshapes=True,
)

with FaceLandmarker.create_from_options(options) as landmarker:
    # Synchronous single-image call (stateless across images)
    mp_image = mp.Image.create_from_file("./Resources/actor_img/kang1.jpg")
    result = landmarker.detect(mp_image)

# Predict 478 3D facial mesh landmarks and 52 ARKit expression blendshapes
print(result)    # ----- 그물망 형태의 478개 얼굴 좌표값



# ===================================== 모델 학습 ======================================
# ----------------------------------------------------------------
# 머신러닝(분류모델) OR 딥러닝(CNN)
# 데이터 : result = 그물망 형태의 478개 얼굴 좌표값
# 라벨  : Image Argumentation 시 생성한 폴더명(kang/park/me)
# ----------------------------------------------------------------

detector = vision.FaceLandmarker.create_from_options(options)

# 얼굴 478개 좌표에서 순수 이목구비 비율만 추출하는 정규화 함수
# MinMaxScale (0~1)
def get_normalized_features(face_landmarks):
  coords = np.array([[lm.x, lm.y, lm.z] for lm in face_landmarks])
  coords = coords - coords[1]  # 코끝(1번) 기준으로 원점 이동
  max_dist = np.max(np.linalg.norm(coords, axis=1))
  if max_dist > 0:
    coords = coords / max_dist  # 얼굴 크기에 상관없이 비율 통일
  return coords.flatten()


# 학습 데이터 로드 (./Resources/actor_img_aug 내 폴더명을 라벨로 사용)
BASE_DIR = "./Resources/actor_img_aug"
TEST_DIR = os.path.join(BASE_DIR, "test")     # 모델이 맞힐 사진

# 'test' 폴더를 제외한 나머지 하위 폴더명(kang, me, park)을 클래스 목록으로 추출
class_names = sorted([
    d
    for d in os.listdir(BASE_DIR)
    if os.path.isdir(os.path.join(BASE_DIR, d)) and d.lower() != "test"
])
print("학습할 라벨(cls) 목록:", class_names)   # => kang / me / park


# 문제지 / 답안지
X_train, y_train = [], []

for label_idx, cls_name in enumerate(class_names):
  cls_folder = os.path.join(BASE_DIR, cls_name)
  # ------------------------ fname = 각 3개 폴더당 약 300개 이미지명
  # 1) train이 될 사진 로드(확장자 확인)
  for fname in os.listdir(cls_folder):
    if not fname.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
      continue

    # 2) train 데이터 경로 > 이미지 객체로 변환
    img_path = os.path.join(cls_folder, fname)
    img = cv2.imread(img_path)
    if img is None:
      continue

    img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=img_rgb)
    result = detector.detect(mp_image)

    # 문제지 답안지 리스트에 넣기
    if result.face_landmarks:
      feat = get_normalized_features(result.face_landmarks[0])
      X_train.append(feat)         # ----- 문제지 : 478개 좌표
      y_train.append(label_idx)    # ----- 답안지 : kang[0] me[1] park[2]


# ML 학습 --------------------------------------------------------
# 추출된 얼굴 특징으로 분류기 학습
clf = RandomForestClassifier(n_estimators=100, random_state=42)
clf.fit(np.array(X_train), np.array(y_train))
print(f"총 {len(X_train)}장의 얼굴 데이터 학습 완료!\n")
# ---------------------------------------------------------------


#  test 폴더 내 사진들의 얼굴 분류 및 바운딩 박스/cls 시각화
if not os.path.exists(TEST_DIR):
  raise FileNotFoundError(f"테스트 폴더를 찾을 수 없습니다: {TEST_DIR}")

# 1) teset 사진 로드(확장자 확인)
for fname in sorted(os.listdir(TEST_DIR)):
  if not fname.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
    continue

# 2) test 데이터 경로 > 이미지 객체로 변환
  test_path = os.path.join(TEST_DIR, fname)
  img = cv2.imread(test_path)
  if img is None:
    continue

  img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
  mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=img_rgb)

  # 얼굴 탐지 실행 :: face_landmarker
  detection_result = detector.detect(mp_image)
  h, w, c = img.shape


# 여기부터 공통함수로 활용 가능 --------------------------------------------------------------------------------
  if detection_result.face_landmarks:
    for face_idx, face_landmarks in enumerate(detection_result.face_landmarks):
      # (1) 픽셀 좌표 계산 및 바운딩 박스 영역 추출
      xs = [int(lm.x * w) for lm in face_landmarks]
      ys = [int(lm.y * h) for lm in face_landmarks]
      x_min, y_min = max(0, min(xs)), max(0, min(ys))
      x_max, y_max = min(w, max(xs)), min(h, max(ys))

      # (2) 얼굴 특징 정규화 후 클래스(cls) 예측
      feat = get_normalized_features(face_landmarks)
      pred_idx = clf.predict([feat])[0]
      prob = clf.predict_proba([feat])[0][pred_idx] * 100
      pred_cls = class_names[pred_idx]
      print(f"[{fname}] 얼굴 {face_idx+1} -> 예측 cls: {pred_cls} ({prob:.1f}%)")

      # ------------------------------------------------------------------------------
      # (3) 바운딩 박스 그리기 (초록색)
      cv2.rectangle(img, (x_min, y_min), (x_max, y_max), (0, 255, 0), 2)

      # (4) 바운딩 박스 위에 예측된 cls 텍스트 표시
      label_text = f"{pred_cls} ({prob:.1f}%)"
      text_y = y_min - 10 if y_min - 10 > 20 else y_min + 25
      cv2.putText(img, label_text, (x_min, text_y), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2,)
  else:
    print(f"[{fname}] 얼굴을 찾을 수 없습니다.")
# 여기까지 공통함수로 활용 가능 --------------------------------------------------------------------------------


  # 결과 출력 (아무 키나 누르면 다음 테스트 사진으로 넘어감)
  cv2.imshow("MediaPipe Face Classification", img)
  cv2.waitKey(0)

cv2.destroyAllWindows()
detector.close()
# =====================================================================================



# ======================== 단일학습 : OpenCV 이용한 바운딩박스 시각화 ========================
# image_path = "./Resources/actor_img/kang1.jpg"
# annotated_img = cv2.imread(image_path)
# h, w, _ = annotated_img.shape
#
# # 랜드마크 좌표 바운딩 박스 계산 및 그리기
# if result.face_landmarks:
#     for face_landmarks in result.face_landmarks:
#         # 정규화된 좌표(0~1)를 실제 이미지 픽셀 좌표로 변환
#         x_coords = [int(lm.x * w) for lm in face_landmarks]
#         y_coords = [int(lm.y * h) for lm in face_landmarks]
#
#         # 바운딩박스 그릴 좌표 (YOLO.xyxy)
#         x_min, x_max = max(0, min(x_coords)), min(w, max(x_coords))
#         y_min, y_max = max(0, min(y_coords)), min(h, max(y_coords))
#
#         # face_blendshapes[0][0] == 52개 표정 중 0번 인덱스 neutral(무표정)
#         #score = result.face_blendshapes[0][0].score
#         score = 1.0
#         label = f"face {score:.2f}"
#
#         print(f"객체명: face   신뢰도: {score:.4f}   좌표: [{x_min}, {y_min}, {x_max}, {y_max}]")
#
#         # 바운딩 박스 그리기 (보라색 계열 BGR: (255, 80, 150))
#         box_color = (0, 255, 0)
#         cv2.rectangle(annotated_img, (x_min, y_min), (x_max, y_max), box_color, 2)
#
#         # 라벨 배경 박스 및 흰색 텍스트 그리기
#         (text_w, text_h), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.6, 2)
#         cv2.rectangle(annotated_img, (x_min, y_min - text_h - 8), (x_min + text_w + 4, y_min), box_color, -1)
#         cv2.putText(annotated_img, label, (x_min + 2, y_min - 5), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
#
# # 결과 시각화
# annotated_img_rgb = cv2.cvtColor(annotated_img, cv2.COLOR_BGR2RGB)
# plt.figure(figsize=(8, 6))
# plt.imshow(annotated_img_rgb)
# plt.title(f"Object Detecting : {label}", fontsize=16)
# plt.axis("off")
# plt.show()
# =====================================================================================



# ========================= YOLO 객체탐지 =========================
# model = YOLO("yolo11n-seg.pt")
# results = model.predict(source="./Resources/actor_img/kang1.jpg")
#
# for res in results :
#     for box in res.boxes :
#         x1, y1, x2, y2 = box.xyxy.tolist()[0]
#         conf     = float(box.conf[0])
#         cls_id   = int(box.cls[0])
#         cls_name = model.names[cls_id]
#         print(box)
#         print(f'객체명 : {cls_name} \t
#                 신뢰도 : {conf:.4f} \t
#                 좌표 : {x1:.1f}, {y1:.1f}, {x2:.1f}, {y2:.1f}')
#
# img_matrix = results[0].plot()
#
# img_matrix = results[0].plot()
# img_rgb = cv2.cvtColor(img_matrix, cv2.COLOR_BGR2RGB)
# plt.figure(figsize=(6,6))
# plt.imshow(img_rgb)
# plt.title("Object Detecting")
# plt.axis("off")
# plt.show()
# =============================================================