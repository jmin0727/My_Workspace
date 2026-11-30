from flask import Flask, render_template, request
import joblib
import os
from transformers import pipeline
from PIL import Image
import uuid
import numpy as np


app = Flask(__name__)


# 업로드 파일 저장 위치
UPLOAD_FOLDER = "static/upload_catdog"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

# flask 환경변수 세팅
app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 100 * 1024 * 1024  # 최대 100MB

# 모델은 서버 시작 시 한 번만 로드
model = pipeline(
    "image-classification",
    model="dima806/dogs_cats_image_detection"
)

# =======================================================================================

# 1. 입력화면 열기 /catdog
@app.route("/catdog")
def catdog():
    return render_template("form_catdog.html")


# 2. POST·입력값 처리 /predict_catdog
MY_ALLOWED_EXTENSIONS = ["png", "jpg", "jpeg"]
@app.route("/predict_catdog", methods=["POST"])
def predict_catdog():
    error = ""
    dog_score = 0.0
    save_path = "경로없음"
    current_label = ""

    file = request.files.get("myfile")
    if file is None or file.filename == "":
        error = "사진이 없습니다. 사진을 업로드하세요."
    else :
        # ---- 확장자 검사 로직 생략 (정상적 파일로만 테스트 할 것 : aaa.jpg  bbb.png)
        fname = file.filename
        flist = fname.split(".")
        fext = flist[1].lower()

        if fext not in MY_ALLOWED_EXTENSIONS:
            error = "파일 확장자는 png, jpg, jpeg만 가능합니다."
        else :
            img = (Image.open(file.stream).convert("RGB"))

            # 서버에 저장할 랜덤 파일명
            filename = f"{uuid.uuid4().hex}.jpg"
            save_path = os.path.join(
                app.config["UPLOAD_FOLDER"], filename)
            img.save(save_path, format="JPEG")

# --------- 예측
            predictions = model(img)
            # 가장 높은 확률의 결과
            best = max(predictions, key=lambda x: x["score"])
            label = best["label"].lower()
            score = np.round(best["score"] * 100, 2)
            if label in ("dogs", "dog"):
                result = "강아지"
            elif label in ("cats", "cat"):
                result = "고양이"
            else:
                result = best["label"]


# 4. 결과화면 표시
    save_path = "/" + save_path.replace("\\", "/")
    return render_template("result_predict_catdog.html"
                           , MYPRED = score
                           , MYLABEL = result
                           , MYIMG = save_path
                           , MYERROR = error)

# --------- 이 파일 안에서 플라스크를 실행한 거라면 아래 서버를 띄워라
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=9991, debug=True)   # debug = 개발자 모드(개발 끝나면 막아야 함)