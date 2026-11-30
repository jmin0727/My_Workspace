from flask import Flask , render_template , request
import random, joblib


app = Flask(__name__)
best_model = joblib.load('lec12_titanic_best_model.pkl')

# ----------------------------
@app.route("/")
def index():
    return render_template( "index.html")

@app.route("/table")
def table():
    return render_template( "table.html")

@app.route("/chart")
def chart():
    return render_template( "chart.html")


# ----------------------------
@app.route("/test")
def test():
    return render_template( "test_rest.html")

@app.route("/test_rest", methods=['POST'])
def test_rest():
    vuid = request.form.get("uid")
    vupw = request.form.get("upw")
    print(vuid, vupw)
    return "서버응답 : ok"

# ----------------------------
@app.route("/test_rest_chart", methods=['POST'])
def test_rest_chart():
    # mylist = [
    #         ['data1', 30, 20, 150, 140, 150, 50],
    #         ['data2', 50, 20, 120, 100, 150, 250]
    #         ]
    mylist = [      # --- list 값 랜덤변경
        ['data1'] + [random.randint(10, 200) for _ in range(6)],
        ['data2'] + [random.randint(10, 200) for _ in range(6)]
    ]
    return mylist

# ------------------------------------------------------------
# Titanic
# ------------------------------------------------------------
@app.route("/generate_titanic_data", methods=['POST'])
def generate_titanic_data():
    vcnt = (int)(request.form.get("cnt"))

    test_data = []
    for _ in range(vcnt):
        plcass = random.randint(1, 3)
        name = random.randint(0, 3)
        sex = random.randint(0, 1)
        age = round(random.uniform(0.0, 80.0), 1)
        sibsp = random.randint(0, 20)
        parch = random.randint(0, 20)
        fare = round(random.uniform(0.0, 500.0), 2)
        embarked = random.randint(0, 2)

        age_group = float(age // 10)
        family_cnt = int(sibsp + parch + 1)
        fare_rate = float(round( fare / family_cnt, 2 ))

        IsAlone = 1
        if family_cnt > 1:
            IsAlone = 0
        FareBin = 0
        if fare <= 7.91:
            FareBin = 0
        elif fare <= 14.45:
            FareBin = 1
        elif fare <= 31.00:
            FareBin = 2
        else:
            FareBin = 3

        # --- [[]] 2D array
        test_data.append([plcass, name, sex, age, sibsp, parch, fare, embarked, age_group, family_cnt, fare_rate, IsAlone, FareBin])

        pred = 0
        pred = best_model.predict(test_data)

        # ----- 예측 처리
        msg = ""
        if pred == 1:
            msg = "생존"
        elif pred == 0:
            msg = "사망"
        else:
            msg = "오류"

        test_data[-1].append(msg)

        print(test_data)
    return test_data

# ----------------------------
if __name__ == '__main__':
    app.run(host="0.0.0.0", port=7998, debug=True)