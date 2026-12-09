import uvicorn
from fastapi import FastAPI
import os, re
from pathlib import Path
from dotenv import load_dotenv, find_dotenv
import pandas as pd
import numpy as np
import requests


app = FastAPI(title="MY API 문서", version="0.0.1", description="연습용")



# ===============================================================================
# 메인화면
# ===============================================================================
@app.get("/")
def index():
    return {"message": "Hello, FastAPI!"}


# ===============================================================================
# FastAPI 호출 테스트
# HTTP URL : http://localhost:9991/items?item_id=3&seq=4&uname=kim   ---- FLASK
# REST URI : http://localhost:9991/items/3/4/kim   ---- UVICORN :: 보안성
# ===============================================================================
@app.get("/items/{item_id}/{seq}/{uname}")
def read_item(item_id: int, seq: int, uname: str | None = None):
    return {"item_id": item_id, "res": f"{uname}님 구매 완료"}




# ---------------------------------------------------------------
# NEIS API 호출 위한 세팅 정보
load_dotenv("C:/IT/python_workspace/prj_nutrient/.env")
API_KEY     = os.getenv("NEIS_API_KEY")
BASE_URL = 'https://open.neis.go.kr/hub'
# ---------------------------------------------------------------


# ===============================================================================
# NEIS API 호출 후 급식정보 가져오기
# GET http://localhost:9991/api_meal_call/{B10}/{잠실고등학교}/001
# ===============================================================================
@app.get("/api_meal_call/{v_sc_code}/{v_school_name}/001")   # --- 001은 페이크 ㅎ
def api_meal_call(v_sc_code:str, v_school_name:str):

    # --------------- [1] 학교 코드 찾기 ---------------
    url = "https://open.neis.go.kr/hub/schoolInfo"
    param = {
        'KEY':API_KEY,
        'Type':'json',
        'pIndex':1,
        'pSize':10,
        'ATPT_OFCDC_SC_CODE':v_sc_code,   #'B10'
        # 'SD_SCHUL_CODE':'7010107',
        'SCHUL_NM': v_school_name
        }
    res = requests.get(url, params=param)
    data = res.json()
    v_school_code = data["schoolInfo"][1]["row"][0]["SD_SCHUL_CODE"]

    # --------------- [2] 학교 급식 찾기 ---------------
    url = "https://open.neis.go.kr/hub/mealServiceDietInfo"
    param = {
    'KEY': API_KEY,
    'Type': 'json',
    'pIndex': 1,
    'pSize': 10,
    'ATPT_OFCDC_SC_CODE': v_sc_code,
    'SD_SCHUL_CODE': v_school_code,
    'MLSV_FROM_YMD': 20261001,
    'MLSV_TO_YMD': 20261101
    }
    res = requests.get(url, params=param)
    data = res.json()
    # return data     ---- 가공없이 그대로 주기

    # --------------- [3] 필요 정보만 가공 ---------------
    rows = data['mealServiceDietInfo'][1]['row']
    for meal in rows:
        # 1. 급식일자 (YYYYMMDD -> YYYY-MM-DD 포맷팅)
        raw_date = meal['MLSV_YMD']
        meal_date = f'{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}'

        # 2. 식단(<br/> 또는 <br> 태그를 줄바꿈으로 변환)
        dishes = re.sub(r'<br\s*/?>', '\n', meal['DDISH_NM'])

        # 3. 칼로리 정보
        calories = meal['CAL_INFO']

        # 4. 영양정보(<br/> 또는 <br> 태그를 줄바꿈으로 변환)
        nutrition = re.sub(r'<br\s*/?>', '\n', meal['NTR_INFO'])

    # --------------- [4] 결과값 json으로 리턴 ---------------
    return {"급식일자":meal_date,
            "칼로리": calories,
            "식단메뉴": dishes,
            "영양정보": nutrition,
            }
# ===============================================================================





if __name__ == "__main__":
    uvicorn.run("step8_FastAPI_테스트:app", host="127.0.0.1", port=9991, reload=True)
    # FLASK :: app.run(host="0.0.0.0", port=8000, debug=True)