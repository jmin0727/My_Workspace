# consumer.py
# ------------------------------------------------------------
# Kafka 의 deal-events 토픽을 계속 읽으면서 DB(salesflow.db)에 반영하는 코드입니다.
# 이 버전에서는 웹 서버(app.py)가 시작할 때 백그라운드 스레드로 함께 실행합니다. (start_background)
# 웹 서버, 시뮬레이터와 DB 연결 하나를 함께 쓰기 위해서입니다.
#
# 이벤트 종류는 세 가지입니다.
#
#   CREATE / UPDATE : 영업 건 등록/수정
#       1) 이미 처리한 이벤트인지 확인 (중복이면 무시)
#       2) deals 테이블에 신규 등록 또는 수정
#       3) 바뀐 항목마다 deal_history 에 변경 이력 기록
#       4) 알림 검사 -> alerts 에 저장
#            - 계약 실패(Lost)로 바뀌면      : LOST    알림
#            - 계약이 평소와 많이 다르면     : ANOMALY 알림 (금액·기간, IsolationForest 모델)
#
#   DAY_CLOSE : "가상의 하루가 끝났다"는 신호 (시연용 시뮬레이터가 하루가 끝날 때마다 보냄)
#       처리 기록만 남깁니다. (예전에는 여기서 다음 주/달 매출을 예측했지만,
#       매출 예측은 2017년 실제 데이터 검증으로 바꿔서 실시간 예측은 하지 않습니다. 문제 기록 D-32)
#
# 실행:  python app.py  (consumer 는 자동으로 같이 시작)
#
# 이벤트(JSON) 형식
#   {
#     "event_id": "a1b2...",                         # 이벤트 고유 번호
#     "event_type": "CREATE" / "UPDATE" / "DAY_CLOSE",
#     "opportunity_id": "1C1I7A6R",                  # (DAY_CLOSE 에는 없음)
#     "data": { sales_agent, product, account, deal_stage, engage_date, close_date, close_value },
#             # DAY_CLOSE 일 때는  { "date": "2018-01-01" }
#     "event_time": "2026-10-16 14:30:00",
#     "source": "web" / "simulator"
#   }
#   ※ CREATE/UPDATE 의 data 에는 DEAL_FIELDS 7개 항목이 항상 모두 들어 있어야 합니다. (비어 있는 값은 null)
# ------------------------------------------------------------
import json
import threading
import uuid

import joblib
from kafka import KafkaConsumer

from config import (KAFKA_SERVER, KAFKA_TOPIC, KAFKA_GROUP, DEAL_FIELDS,
                    ANOMALY_MODEL_PATH)
from db import get_conn
from ml_features import deal_features, check_deal_anomaly
from utils import now_str, is_changed, kafka_is_up


def load_models():
    """
    모델 파일을 읽어옵니다. 프로그램 시작할 때 한 번만 읽습니다. (문제 기록 P-04)
    돌려주는 값: {"anomaly": 이상 탐지 모델 정보}  (파일이 없으면 이상 탐지만 꺼진 채로 계속 실행)
    """
    try:
        anomaly = joblib.load(ANOMALY_MODEL_PATH)
    except FileNotFoundError:
        anomaly = None
        print(f"[알림] {ANOMALY_MODEL_PATH.name} 파일이 없어 계약 이상 탐지는 동작하지 않습니다. (python train_model.py 를 실행하세요)")
    return {"anomaly": anomaly}


def add_history(conn, opp_id, change_type, field_name, old_value, new_value, now):
    """변경 이력 한 줄을 저장합니다. (값은 문자열로 저장)"""
    conn.execute(
        "INSERT INTO deal_history (opportunity_id, change_type, field_name, old_value, new_value, changed_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (opp_id, change_type, field_name,
         None if old_value is None else str(old_value),
         None if new_value is None else str(new_value),
         now),
    )


def add_alert(conn, opp_id, alert_type, message, now):
    conn.execute(
        "INSERT INTO alerts (opportunity_id, alert_type, message, created_at) VALUES (?, ?, ?, ?)",
        (opp_id, alert_type, message, now),
    )


def check_anomaly(conn, deal, anomaly_info):
    """
    성사(Won)된 건이 '평소와 다른지' 모델로 검사합니다. (금액과 영업 기간)
    이상이면 알림 메시지(문자열)를, 정상이면 None 을 돌려줍니다.
    """
    if anomaly_info is None or deal["deal_stage"] != "Won":
        return None

    row = conn.execute("SELECT sales_price FROM products WHERE product = ?", (deal["product"],)).fetchone()
    if row is None:
        return None

    features = deal_features(deal["close_value"], row["sales_price"], deal["engage_date"], deal["close_date"])
    if features is None:
        return None
    ratio, days = features

    is_bad, reasons = check_deal_anomaly(anomaly_info, ratio, days)
    if not is_bad:
        return None
    who = deal["account"] or "고객사 미정"
    return f"{who} / {deal['product']}: " + ", ".join(reasons)


def apply_day_close(conn, date_text):
    """'가상의 하루(date_text)가 끝났다'는 이벤트. 그날 수주 건수와 매출만 출력합니다."""
    row = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(close_value), 0) FROM deals WHERE deal_stage = 'Won' AND close_date = ?",
        (date_text,)).fetchone()
    return f"DAY_CLOSE {date_text}: 하루 마감 (수주 {row[0]}건, 매출 ${row[1]:,.0f})"


def apply_event(conn, event, models):
    """이벤트 하나를 DB에 반영하고, 처리 결과를 짧은 문장으로 돌려줍니다."""
    if event["event_type"] == "DAY_CLOSE":
        return apply_day_close(conn, event["data"]["date"])

    opp_id = event["opportunity_id"]
    new = event["data"]
    now = now_str()
    values = [new.get(f) for f in DEAL_FIELDS]    # DEAL_FIELDS 순서대로 값만 꺼낸 리스트

    old = conn.execute("SELECT * FROM deals WHERE opportunity_id = ?", (opp_id,)).fetchone()

    if event["event_type"] == "CREATE":
        if old is not None:
            return f"무시: {opp_id} 는 이미 있는 영업 건입니다."
        conn.execute(
            "INSERT INTO deals (opportunity_id, sales_agent, product, account, deal_stage, "
            "engage_date, close_date, close_value, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [opp_id] + values + [now, now],
        )
        add_history(conn, opp_id, "CREATE", "record", None, f"신규 등록 ({new['deal_stage']})", now)
        changed_fields = list(DEAL_FIELDS)      # 새로 만든 건은 모든 항목이 '바뀐 것'
        old_stage = None

    elif event["event_type"] == "UPDATE":
        if old is None:
            return f"무시: {opp_id} 영업 건을 찾을 수 없습니다."
        changed_fields = []
        for field in DEAL_FIELDS:
            if is_changed(old[field], new.get(field)):
                add_history(conn, opp_id, "UPDATE", field, old[field], new.get(field), now)
                changed_fields.append(field)
        if not changed_fields:
            return f"무시: {opp_id} 바뀐 내용이 없습니다."
        conn.execute(
            "UPDATE deals SET sales_agent=?, product=?, account=?, deal_stage=?, "
            "engage_date=?, close_date=?, close_value=?, updated_at=? WHERE opportunity_id=?",
            values + [now, opp_id],
        )
        old_stage = old["deal_stage"]

    else:
        return f"무시: 알 수 없는 이벤트 종류 {event['event_type']}"

    # ---- 알림 검사 ----
    alert_count = 0
    stage = new["deal_stage"]

    if stage == "Lost" and old_stage != "Lost":
        who = new.get("account") or "고객사 미정"
        add_alert(conn, opp_id, "LOST", f"계약 실패: {who} / {new['product']} / 담당 {new['sales_agent']}", now)
        alert_count += 1

    # 금액, 단계, 날짜 중 하나라도 바뀐 Won 건만 이상 탐지 (영업 기간이 날짜에서 나오므로 날짜도 포함)
    check_fields = {"close_value", "deal_stage", "engage_date", "close_date"}
    if stage == "Won" and check_fields & set(changed_fields):
        message = check_anomaly(conn, new, models["anomaly"])
        if message:
            add_alert(conn, opp_id, "ANOMALY", message, now)
            alert_count += 1

    return f"{event['event_type']} {opp_id} -> 변경 {len(changed_fields)}항목, 알림 {alert_count}건"


def handle_event(event, models):
    conn = get_conn()
    try:
        with conn:   # 이 블록이 끝나면 자동 commit, 중간에 오류가 나면 자동 rollback
            cur = conn.execute(
                "INSERT OR IGNORE INTO processed_events (event_id, processed_at) VALUES (?, ?)",
                (event["event_id"], now_str()),
            )
            if cur.rowcount == 0:     # 이미 같은 event_id 가 있었다는 뜻 = 중복 이벤트
                print("[무시] 이미 처리한 이벤트:", event["event_id"])
                return
            print("[처리]", apply_event(conn, event, models))
    finally:
        conn.close()


def run(stop_event=None):
    """
    Kafka 에서 이벤트를 받아 DB 에 반영하는 반복문. (app.py 가 백그라운드 스레드로 실행)
    Kafka 가 아직 꺼져 있으면 3초마다 다시 확인하며 기다립니다. stop_event 가 켜지면 끝납니다.
    """
    stop_event = stop_event or threading.Event()
    models = load_models()
    get_conn()                    # DB 준비 (DB 파일이 없으면 CSV 로 만듦)

    while not kafka_is_up():
        print(f"[consumer] Kafka 서버({KAFKA_SERVER})에 연결할 수 없습니다. Kafka 를 켜 주세요. 3초 뒤 다시 확인합니다.")
        if stop_event.wait(3):
            return

    # 지난 실행 때의 이벤트는 이미 DB 파일에 반영되어 있으므로, consumer 는 매번 새 그룹으로 '지금부터' 읽습니다.
    # (옛 이벤트를 다시 읽어도 processed_events 로 중복은 걸러지지만, --reset 뒤에는 옛 이벤트가 섞이면 안 되기 때문)
    consumer = KafkaConsumer(
        KAFKA_TOPIC,
        bootstrap_servers=KAFKA_SERVER,
        group_id=f"{KAFKA_GROUP}-{uuid.uuid4().hex[:8]}",
        auto_offset_reset="latest",
        enable_auto_commit=True,
        value_deserializer=lambda x: json.loads(x.decode("utf-8")),
    )
    print(f"[consumer] 연결 중... '{KAFKA_TOPIC}' 토픽")

    ready = False
    while not stop_event.is_set():
        batches = consumer.poll(timeout_ms=1000)       # 1초 동안 기다리며 새 이벤트를 가져옴
        if not ready and consumer.assignment():
            # 토픽의 파티션을 배정받은 뒤부터 이벤트를 받을 수 있습니다.
            print("[consumer] 준비 완료! 이제 이벤트를 받을 수 있습니다.")
            ready = True

        for records in batches.values():
            for message in records:
                event = message.value
                try:
                    handle_event(event, models)
                except Exception as e:
                    # 이벤트 하나가 잘못돼도 프로그램 전체가 멈추지 않게 오류만 출력하고 계속 진행
                    print("[오류] 이벤트 처리 실패:", e, "/ 이벤트:", event)
    consumer.close()


def start_background():
    """consumer 를 백그라운드 스레드로 시작합니다. (app.py 에서 호출) (스레드, 멈추는 신호) 를 돌려줍니다."""
    stop_event = threading.Event()
    thread = threading.Thread(target=run, args=(stop_event,), name="consumer", daemon=True)
    thread.start()
    return thread, stop_event


def main():
    print("이 버전은 consumer 가 웹 서버(app.py) 안에서 함께 실행됩니다. (DB 연결을 같이 쓰기 위해)")
    print("-> python app.py 만 실행하세요.")


if __name__ == "__main__":
    main()
