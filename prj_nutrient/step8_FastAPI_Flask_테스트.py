from flask import Flask, render_template, render_template_string
import requests
import base64
from pathlib import Path
import pandas as pd

import cv2
from ultralytics import YOLO

app = Flask(__name__)


# ------------ 급식정보 FastAPI -----------------------
FAST_API_BASE_URL = "http://127.0.0.1:9991"

# ------------ best.pt, 테스트 이미지 가져오기 -----------------------
BASE_DIR = Path(__file__).resolve().parent
MODEL_PATH = BASE_DIR / "runs" / "food_426_s" / "weights" / "best.pt"
TEST_IMG = (BASE_DIR / "datasets" / "food_426" / "images" / "val" / "0528_2103_b_jpg.rf.7c25a00663f0219a59eb16402f638bc8.jpg")
BEST_MODEL = YOLO(str(MODEL_PATH))

# ------------ 식약처 영양소DB 가져오기 -----------------------
DB_PATH = BASE_DIR / "datasets" / "db" / "식약처_영양소DB.csv"
ntr_db_df = pd.read_csv(DB_PATH, encoding="utf-8-sig")





def MY_YOLO_PREDICT(TEST_IMG):
    # ------------ best.pt로 테스트 이미지 탐지 ------------
    result = BEST_MODEL.predict(source=TEST_IMG, conf=0.25, save=False)[0]

    # ------------ 웹 해상도 : 인코딩된 이미지 ------------
    pred_img = result.plot()     # ---- 박스, 세그먼트, 이름, 신뢰도 그려져 있음
    _, buffer = cv2.imencode('.jpg', pred_img)
    img_base64 = base64.b64encode(buffer).decode("utf-8")

    # ------------ (탐지된 이름 == 식약처DB.food_name) 영양소 정보 가져오기 ------------
    detected_ntr_list = []
    total_ntr = {"kcal": 0.0, "carb": 0.0, "prot": 0.0, "fat": 0.0, "sugar": 0.0, "sodium": 0.0, "chol": 0.0}

    # ------------ 탐지된 객체 이름, 신뢰도 :: 별도 디자인으로 웹에 출력 ------------
    detected_list = []
    if result.boxes is not None:
        for box in result.boxes:
            cls_id = int(box.cls[0])
            cls_name = result.names[cls_id]
            conf = float(box.conf[0])
            detected_list.append(f"{cls_name} ({conf:.1%})")

            #  ------------ 식약처 DB에서 food_name이 일치하는 행 조회 ------------
            match_df = ntr_db_df[ntr_db_df["food_name"] == cls_name]
            if not match_df.empty:
                row = match_df.iloc[0]  # 첫 번째 일치 행 가져오기
                item_ntr = {
                    "name": cls_name,
                    "conf": f"{conf:.1%}",
                    "matched": True,
                    "cate": row["food_cate_name"],
                    "kcal": round(float(row["kcal"]), 1),
                    "carb": round(float(row["carb"]), 1),
                    "prot": round(float(row["prot"]), 1),
                    "fat": round(float(row["fat"]), 1),
                    "sugar": round(float(row["sugar"]), 1),
                    "sodium": round(float(row["sodium"]), 1),
                    "chol": round(float(row["chol"]), 1),
                }
                for k in total_ntr:
                    total_ntr[k] = round(total_ntr[k] + item_ntr[k], 1)
            else:
                item_ntr = {
                    "name": cls_name,
                    "conf": f"{conf:.1%}",
                    "matched": False,
                }
            detected_ntr_list.append(item_ntr)


    return img_base64, detected_list, detected_ntr_list



# ===============================================================================
# 메인화면
# ===============================================================================
@app.route("/")
def index():
    v_sc_code = "B10"
    v_school_name = "잠실고등학교"

    res = requests.get(f"{FAST_API_BASE_URL}/api_meal_call/{v_sc_code}/{v_school_name}/001")
    api_json_data = res.json()
    # {"급식일자": meal_date,
    # "칼로리": calories,
    # "식단메뉴": dishes,
    # "영양정보": nutrition,
    # }

    # ------------ 업로드 된 테스트 이미지 탐지 결과 ------------
    img_base64, detected_list, detected_ntr_list = MY_YOLO_PREDICT(TEST_IMG)


    return render_template(
        "index.html",
        MY_SCHOOL_NAME    = v_school_name,
        MY_DATA           = api_json_data,
        MY_YOLO_PRED_IMG  = img_base64,
        MY_YOLO_PRED_CLS_LIST = detected_list,
        MY_YOLO_PRED_NTR_LIST = detected_ntr_list
    )



if __name__ == '__main__':
    app.run(host='127.0.0.1', port=7799, debug=True)