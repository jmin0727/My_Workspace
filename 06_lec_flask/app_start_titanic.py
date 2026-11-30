from flask import Flask, render_template, request
import joblib


app = Flask(__name__)

best_model = joblib.load('lec12_titanic_best_model.pkl')

# =======================================================================================

# 1. 입력화면 열기 /titanic
@app.route("/titanic")
def Titanic():
    return render_template("form_Titanic.html")



# 2. POST·입력값 처리 /form_Titanic
@app.route("/form_Titanic", methods=["POST"])
def predict_titanic():
    pclass = int(request.form.get("pclass"))
    name = int(request.form.get("name"))
    sex = int(request.form.get("sex"))
    age = float(request.form.get("age"))
    sibsp = int(request.form.get("sibsp"))
    parch = int(request.form.get("parch"))
    fare = float(request.form.get("fare"))
    embarked = int(request.form.get("embarked"))

    # 파생변수 생성
    age_group = age // 10
    family_cnt = sibsp + parch +1
    fare_rate = fare / family_cnt

    # 1인 고객
    IsAlone = 1
    if (family_cnt > 1) :
        IsAlone = 0

    # 요금 4분위 구분
    FareBin = 0
    if fare <= 7.91:
        FareBin = 0
    elif fare <= 14.45:
        FareBin = 1
    elif fare <= 31.00:
        FareBin = 2
    else:
        FareBin = 3


    # 출력 확인
    print(pclass, name, sex, age, sibsp, parch, fare, embarked, age_group, family_cnt, fare_rate, IsAlone, FareBin)



# 3. 예측
# [[]] 2D array 변환
    test_data = [[pclass, name, sex, age, sibsp, parch, fare, embarked, age_group, family_cnt, fare_rate, IsAlone, FareBin]]
    pred = 0

    pred = best_model.predict(test_data)[0]

    # ----- 예측 처리
    msg = ""
    if pred == 1 :
        msg = "생존"
    elif pred == 0 :
        msg = "사망"
    else :
        msg = "오류"

 # 4. 결과화면 표시
    return render_template("result_predict_titanic.html"
                           , MYPRED = msg)

# --------- 이 파일 안에서 플라스크를 실행한 거라면 아래 서버를 띄워라
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=3333, debug=True)   # debug = 개발자 모드(개발 끝나면 막아야 함)