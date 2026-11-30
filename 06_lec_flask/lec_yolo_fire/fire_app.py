import os
import secrets
import json
import requests
from debugpy.adapter import access_token
from flask import Flask, stream_with_context, render_template, request, session, jsonify, redirect, url_for, Response
from urllib.parse import urlencode
import cv2
from ultralytics import YOLO

app = Flask(__name__)


app.secret_key = os.environ.get("FLASK_SECRET_KEY", "this-is-my-secret-key-change-this")
# 세션 쿠키 설정
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_SECURE"]   = False

# --------------------------------------------------
# 2. 카카오 앱 설정
# --------------------------------------------------
REST_API_KEY   = os.environ.get("KAKAO_REST_API_KEY","4b4b5bcad2473ce6965c48af06fc175d")
CLIENT_SECRET  = os.environ.get("KAKAO_CLIENT_SECRET","")
REDIRECT_URI   = "http://localhost:7799/test_kakao_callback"

# 카카오 API 주소
AUTHORIZE_URL = "https://kauth.kakao.com/oauth/authorize"
TOKEN_URL     = "https://kauth.kakao.com/oauth/token"
SEND_URL      = "https://kapi.kakao.com/v2/api/talk/memo/default/send"


# --------------------------------------------------
# YOLO 탐지 설정
# --------------------------------------------------
best_model = YOLO("C:/IT/python_workspace/06_lec_flask/lec_yolo_fire/fire_best.pt")
files = os.listdir("C:/IT/python_workspace/06_lec_flask/lec_yolo_fire/static/videos")
MY_ALLOWED_EXTENSIONS = [".mp4", ".avi", ".mkv"]


# --------------------------------------------------
# YOLO가 탐지한 프레임을 JPG로 변환 후 바이트 스트림으로 웹에 전송
# --------------------------------------------------
def MY_FRAME_TO_IMG(fname) :
    is_send = False
    access_token = session.get('MY_KAKAO_TOKEN')

    _, ext = os.path.splitext(fname)
    ext = ext.lower()
    if ext in MY_ALLOWED_EXTENSIONS:
        print(f'파일명: {fname} -> 확장자: {ext}')

        video_path = f"C:/IT/python_workspace/06_lec_flask/lec_yolo_fire/static/videos/{fname}"
        ####image = cv2.imread(image_path)
        cap = cv2.VideoCapture(video_path)
        while cap.isOpened():
            isTrue, frame = cap.read()
            if not isTrue:
                break

            ####results = best_model(image)
            results = best_model(frame, verbose=False)
            if is_send == False :
                for res in results:
                    for box in res.boxes:
                        x1, y1, x2, y2 = box.xyxy.tolist()[0]
                        conf = float(box.conf[0])
                        cls_id = int(box.cls[0])
                        cls_name = best_model.names[cls_id]

                        if cls_name == 'fire' and conf > 0.5 :
                            conf = conf*100
                            auto_send_msg(f"신뢰도 {conf:.2f}%")
                            is_send = True
                            break

            img_matrix = results[0].plot()
            ret, buffer = cv2.imencode('.jpg', img_matrix)
            frame_bytes = buffer.tobytes()
            yield( b'--frame\r\nContent-Type: image/jpeg\r\n\r\n' + frame_bytes + b'\r\n')
    cap.release()

@app.route("/MY_GET_VIDEO_FRAME/<filename>")
def MY_GET_VIDEO_FRAME(filename) :
    return Response(stream_with_context(MY_FRAME_TO_IMG(filename)),
                    mimetype='multipart/x-mixed-replace; boundary=frame'
                    )


# --------------------------------------------------
# 메인 페이지
# --------------------------------------------------
@app.route("/")
def index():
    return render_template("index.html")


@app.route("/mypage")
def mypage():
    return render_template("mypage.html")


# --------------------------------------------------
# 카카오 로그인 요청
# https://developers.kakao.com/ : 회원가입
# --------------------------------------------------
@app.route("/send_kakao", methods=["POST"])
def send_kakao():
    if not REST_API_KEY or REST_API_KEY == "YOUR_KAKAO_REST_API_KEY":
        return jsonify({"result": "fail","message": "카카오 REST API 키를 설정하세요."})

    # CSRF 방지용 state 생성
    MY_STATE = secrets.token_urlsafe(32)
    # 세션에 state 저장
    session["kakao_state"] = MY_STATE

    print("카카오 로그인 요청 생성 STATE:", MY_STATE)
    print("SESSION:", dict(session))

    params = {
        "client_id"     : REST_API_KEY,
        "redirect_uri"  : REDIRECT_URI,
        "response_type" : "code",
        "state"         : MY_STATE,
        "scope"         : "talk_message"
    }
    auth_url = AUTHORIZE_URL + "?" + urlencode(params)
    return jsonify({"result": "success","auth_url": auth_url})


# --------------------------------------------------
# 카카오 로그인 Callback
# --------------------------------------------------
@app.route("/test_kakao_callback", methods=["GET"])
def test_kakao_callback():
    # 카카오 로그인 오류 확인
    error = request.args.get("error")
    if error:
        description = request.args.get("error_description","")
        return render_template("result.html" ,message=f"카카오 로그인 실패: {error} ({description})"
        )

    # 인가 코드 가져오기
    code = request.args.get("code")
    if not code:
        return render_template("result.html" ,message="인가 코드가 전달되지 않았습니다.")


    # STATE 검증
    received_state = request.args.get("state")
    saved_state = session.get("kakao_state")

    print("카카오 Callback")
    print("전달 STATE:", received_state)
    print("저장 STATE:", saved_state)
    print("SESSION:", dict(session))

    if not saved_state or received_state != saved_state:
        return render_template("result.html", message="중간에 누가 열었어여. 다시 시도하세요.")
    # 검증 성공 후 세션에서 제거
    session.pop("kakao_state", None)

    # --------------------------------------------------
    # 인가 코드로 액세스 토큰 발급 (https://kauth.kakao.com/oauth/token)
    # --------------------------------------------------
    token_data = {
        "grant_type"   : "authorization_code",
        "client_id"    : REST_API_KEY,
        "redirect_uri" : REDIRECT_URI,
        "code"         : code
    }
    # Client Secret 사용 설정 시 포함
    #if CLIENT_SECRET:
    #    token_data["client_secret"] = CLIENT_SECRET

    try:
        token_res = requests.post(TOKEN_URL, data=token_data, timeout=15)
        print("토큰 발급 상태:", token_res.status_code)
        print("토큰 응답:", token_res.text)
        token_res.raise_for_status()
        token_json = token_res.json()
        access_token = token_json.get("access_token")
#----------------------------------------------------------------------------
        session["MY_KAKAO_TOKEN"] = access_token
        #### session.pop("MY_KAKAO_TOKEN", None)
# ----------------------------------------------------------------------------
        if not access_token:
            raise Exception("액세스 토큰이 발급되지 않았습니다.")
    except requests.RequestException as e:
        return render_template("result.html", message=f"토큰 발급 오류: {str(e)}")
    except Exception as e:
        return render_template("result.html", message=f"토큰 처리 오류: {str(e)}")

    return render_template("mypage.html")



# --------------------------------------------------
# 카카오 문자 발송
# https://kapi.kakao.com/v2/api/talk/memo/default/send
# --------------------------------------------------
@app.route("/send_msg", methods=["POST"])
def send_msg():
    msg = request.form.get("msg")  #--------------전송할 문자내용
    if not msg:
        msg = "[기본문자] 산불발생 담당자 확인 요망"

    access_token = session.get('MY_KAKAO_TOKEN')
    if not access_token:
        return "로그인이 필요합니다."  # 또는 redirect(url_for('login'))

    # 카카오톡 인증 정보
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/x-www-form-urlencoded"
    }
    # 메시지 템플릿
    template = {
        "object_type": "text",
        "text": msg,
        "link": {
            "web_url": "https://kakao.com",
            "mobile_web_url": "https://kakao.com"
        },
        "button_title": "확인하기"
    }
    try:
        send_res = requests.post(
            SEND_URL,
            headers=headers,
            data={"template_object": json.dumps(template, ensure_ascii=False)},
            timeout=15
        )
        print("메시지 전송 상태:", send_res.status_code)
        print("메시지 전송 결과:", send_res.text)

        send_res.raise_for_status()
        result = send_res.json()
        if result.get("result_code") == 0:
            message = "카카오톡 메시지 전송 성공!"
        else:
            message = f"메시지 전송 응답: {result}"

    except requests.RequestException as e:
        error_text = ""
        if e.response is not None:
            error_text = e.response.text
        message = (f"메시지 전송 실패: {str(e)} {error_text}")
    except Exception as e:
        message = f"메시지 처리 오류: {str(e)}"

    return message

def auto_send_msg(fire_info):
    msg = f"[긴급문자] 산불발생 {fire_info}"

    access_token = session.get('MY_KAKAO_TOKEN')
    if not access_token:
        return

    # 카카오톡 인증 정보
    headers = {
        "Authorization": f"Bearer {access_token}",
        "Content-Type": "application/x-www-form-urlencoded"
    }
    # 메시지 템플릿
    template = {
        "object_type": "text",
        "text": msg,
        "link": {
            "web_url": "https://kakao.com",
            "mobile_web_url": "https://kakao.com"
        },
        "button_title": "확인하기"
    }
    try:
        send_res = requests.post(
            SEND_URL,
            headers=headers,
            data={"template_object": json.dumps(template, ensure_ascii=False)},
            timeout=15
        )
        print("메시지 전송 상태:", send_res.status_code)
        print("메시지 전송 결과:", send_res.text)

        send_res.raise_for_status()
        result = send_res.json()
        if result.get("result_code") == 0:
            message = "카카오톡 메시지 전송 성공!"
        else:
            message = f"메시지 전송 응답: {result}"

    except requests.RequestException as e:
        error_text = ""
        if e.response is not None:
            error_text = e.response.text
        message = (f"메시지 전송 실패: {str(e)} {error_text}")
    except Exception as e:
        message = f"메시지 처리 오류: {str(e)}"

    return message


if __name__ == "__main__":
    app.run(host="localhost", port=7799, debug=True)
