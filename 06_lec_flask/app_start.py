from flask import Flask, render_template, request
import re
from tensorflow.keras.preprocessing.text import Tokenizer
from konlpy.tag import Okt
import pickle
from tensorflow.keras.preprocessing.sequence import pad_sequences
from tensorflow.keras.models import load_model

app = Flask(__name__)

# --------------------------------------------------
# 토크나이저(사전) 베스트모델은 1번만 가져오면 됨
# 서버 다운 전까지 메모리에 올라가 있음
# JDK 21.0.1 설치 : https://www.oracle.com/kr/java/technologies/downloads/#java21
# --------------------------------------------------
tk = Tokenizer()
with open("./ratings_tokenizer.pkl", "rb") as f:
    tk = pickle.load(f)  # ----------학습에 사용된 사전(vocab)

best_model = load_model("./lec13_best_lstm_model_02_loss_0.3774.keras")


# =======================================================================================

# --------- 플라스크 루트(주소)가 들어오면 리턴 출력해라
@app.route("/")
def test():
    return render_template("test.html")

# =======================================================================================

@app.route("/hello222", methods=['get'])
def hello_222():
    vuid = request.args.get("userid")
    vupw = request.args.get("userpw")
    print(vuid, vupw)
    return f"<p> GET Hello, World! {vuid} {vupw} </p>"


@app.route("/hello", methods=['post'])
def hello_world():
    vuid = request.form.get("userid")  # ---- name 입력
    vupw = request.form.get("userpw")
    vgen = request.form.get("gen")
    print(vuid, vupw, vgen)

    # ------ 서버 처리 끝난 후 (가정)
    mylist = [vuid, vupw, "처리완료"]
    res = "처리완료"

    # ------ 글자로 리턴
    # return f"<p> POST Hello, World! {vuid} {vupw} {vgen} {res} </p>"

    # ------ 별도의 페이지로 리턴
    return render_template("test_result.html"
                           , MYRES=res
                           , MYUID=vuid
                           , MYLIST=mylist)     # ------- html 변수 주의!


@app.route("/login", methods=['POST'])
def login():
    vuid = request.form.get("userid")
    vupw = request.form.get("userpw")

    print(vuid, vupw)

    return render_template(
        "login_result.html",
        MY_ID=vuid,
        MY_PW=vupw
    )

# =======================================================================================
@app.route("/review")
def form_movie_review():
    return render_template("result_predict_review.html")
# =======================================================================
# AI 예측
@app.route("/predict", methods=["POST"])
def predict():
    sent = request.form.get("document")
    print(sent)

    #---- 서버 처리 : 토큰화, 불용처리, 정규화, 패딩... 모델예측... 끝난 이후
    # ==========================================================================
    #stop_words_list = stopwords.words('korea')
    clean_sent_list = []
    okt = Okt()
    word_list = okt.morphs(sent, stem=True)
    p = re.compile(r'^[ㄱ-ㅎㅏ-ㅣ가-힣]{2,}$')
    res = [word for word in word_list if p.match(word)]
    clean_sent_list.append(res)
    print(clean_sent_list)

    # ------ 학습 데이터 전처리 가공에 사용한 토크나이저
    # ------ tk.fit_on_text(clean_sent_list) 사전 다시 만듬, 절대 금지 XXXXXXXX

    # encoded = tk.texts_to_sequences(clean_sent_list)  # ------ 인코딩
    encoded = tk.texts_to_sequences(clean_sent_list)
    print(f"인코딩 : {encoded}")

    # ------ 패딩
    padded = pad_sequences(encoded, maxlen=40)
    print(f"패딩 : {padded}")

    # ------ 이미 학습된 베스트모델 로드
    best_model = load_model("./lec13_best_lstm_model_02_loss_0.3774.keras")

    # ------ 예측
    proba = best_model.predict(padded)
    pred = (proba > 0.5).astype(int).reshape(-1)

    # ------ 서버 처리 : 토큰화, 불용처리, 정규화, 패딩 등 ... 모델 예측 이후
    if proba >= 0.6 and proba <= 1.0 :
        msg = "긍정"
    elif proba >= 0 and proba <= 0.4 :
        msg = "부정"
    elif proba > 0.4 and proba < 0.6 :
        msg = "보통"
    else :
        msg = "오류"

    # if pred == 1 :
    #     msg = "긍정"
    # elif pred == 0 :
    #     msg = "부정"
    # else :
    #     msg = "오류"

    # ------- 리턴 (리뷰 문장 & 긍정/부정)
    return render_template( "result_predict_review.html"
                            , MYDOC = sent
                            , MYRES = msg )
# =======================================================================



# --------- 이 파일 안에서 플라스크를 실행한 거라면 아래 서버를 띄워라
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=9999, debug=True)   # debug = 개발자 모드(개발 끝나면 막아야 함)
