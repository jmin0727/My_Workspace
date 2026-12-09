# producer_sim.py
# ------------------------------------------------------------
# 영업 이벤트를 Kafka 로 계속 보내는 '시연용 시뮬레이터'입니다.
# (수업에서 만든 kafka_producer.py 와 같은 역할입니다.)
#
# ■ 가상 시간: 실제 30초 = 가상의 하루 (config.SIM_SECONDS_PER_DAY)
#    - 지금까지의 마지막 날짜 다음 날부터 시작합니다. (처음에는 2017-12-31 다음 날인 2018-01-01)
#    - 가상의 하루 동안 이벤트(영업 등록/진행/계약)를 약 60개 보냅니다.
#    - 하루가 끝나면 DAY_CLOSE 이벤트를 보냅니다. (consumer 는 하루 마감 기록만 남김)
#    - 매출 예측은 2017년 실제 데이터로만 검증합니다. 시뮬레이터가 만든 매출은 예측에 쓰지 않습니다. (D-32)
#
# ■ 하루에 보내는 이벤트 수는 '분기 안에서 몇 번째 달인지'에 따라 달라집니다.
#    2017년 실제 데이터가 분기 끝 달에 매출이 크고 첫 달에 작은 패턴이어서, 그 흐름을 따라 하기 위함입니다.
#    (시연용 가상 데이터라는 점을 발표 때 밝혀 주세요)
#
# ■ 이벤트 종류 (확률)
#    30% 신규 등록   : 새 영업 건을 Prospecting 단계로 등록
#    35% 접촉 시작   : Prospecting -> Engaging
#    35% 계약 결과   : Engaging -> Won(65%) 또는 Lost(35%)
#    일부(SIM_ABNORMAL_RATE)는 일부러 이상한 계약(너무 싸거나 비싼 금액, 너무 오래 걸린 계약)으로 만듭니다.
#
# 실행(이 버전): 웹 서버(app.py) 안에서 백그라운드 스레드로 실행합니다. (웹 서버와 DB 연결을 같이 쓰기 위해)
#        python app.py --sim                         (서버를 켜면서 바로 시작, 실제 30초 = 하루)
#        python app.py --sim --seconds-per-day 10    (천천히: 실제 10초 = 하루)
#        화면 오른쪽 위 [시뮬레이터] 버튼으로 켜고 끌 수도 있습니다.
# ------------------------------------------------------------
import json
import random
import threading
import time
import uuid
from datetime import datetime, timedelta

from kafka import KafkaProducer

from config import (KAFKA_SERVER, KAFKA_TOPIC, DEAL_FIELDS,
                    SIM_SECONDS_PER_DAY, SIM_EVENTS_PER_DAY, SIM_ABNORMAL_RATE)
from db import get_conn, get_today
from ml_features import daily_revenue, season_factors, month_in_quarter
from utils import now_str, kafka_is_up

RECENT_DAYS = 120    # 평소 계약: 영업을 시작한 지 이 날수 이내인 Engaging 건을 골라 마무리
OLD_DAYS = 160       # 이상 계약(기간): 이 날수보다 오래 끈 Engaging 건을 골라 성사시킴


def random_pick(conn, column):
    """
    기존 영업 건(deals)에서 값 하나를 무작위로 뽑습니다. (내부에서 정한 이름만 쓰므로 안전)
    마스터 목록(products 등)에서 뽑지 않고 deals 에서 뽑는 이유:
    실제 영업 건에 많이 나온 상품·담당자가 더 자주 뽑혀서 2017년 데이터와 비슷한 비율이 되기 때문입니다.
    (마스터에서 균등하게 뽑으면 정가 26,768 짜리 GTK 500 이 7분의 1로 나와 매출이 부풀려집니다.)
    """
    row = conn.execute(
        f"SELECT {column} FROM deals WHERE {column} IS NOT NULL ORDER BY RANDOM() LIMIT 1").fetchone()
    return row[0]


def pick_prospecting_deal(conn):
    row = conn.execute("SELECT * FROM deals WHERE deal_stage = 'Prospecting' ORDER BY RANDOM() LIMIT 1").fetchone()
    return dict(row) if row else None


def pick_engaging_deal(conn, today, old):
    """
    Engaging 건 하나를 무작위로 뽑습니다.
      old=False : 시작한 지 RECENT_DAYS 일 이내인 건 (평소 계약)
      old=True  : 시작한 지 OLD_DAYS 일이 넘은 건 (너무 오래 끈 계약 = 이상 계약 시연용)
    조건에 맞는 건이 없으면 아무 Engaging 건이나 뽑습니다. 아예 없으면 None.
    """
    if old:
        condition, param = "julianday(?) - julianday(engage_date) > ?", OLD_DAYS
    else:
        condition, param = "julianday(?) - julianday(engage_date) <= ?", RECENT_DAYS
    row = conn.execute(
        f"SELECT * FROM deals WHERE deal_stage = 'Engaging' AND engage_date IS NOT NULL AND {condition} "
        "ORDER BY RANDOM() LIMIT 1", (today, param)).fetchone()
    if row is None:
        row = conn.execute("SELECT * FROM deals WHERE deal_stage = 'Engaging' ORDER BY RANDOM() LIMIT 1").fetchone()
    return dict(row) if row else None


def make_close_value(conn, product, abnormal_price):
    """
    Won 건의 계약 금액을 만듭니다. (정가 x 비율)
    대부분은 실제 데이터와 비슷한 비율(평균 0.996, 표준편차 0.099)이고,
    abnormal_price=True 이면 일부러 이상한 비율을 써서 이상 탐지를 시연합니다.
    """
    price = conn.execute("SELECT sales_price FROM products WHERE product = ?", (product,)).fetchone()[0]
    if abnormal_price:
        ratio = random.choice([0.35, 0.45, 1.8, 2.5])
    else:
        ratio = min(max(random.gauss(0.996, 0.099), 0.70), 1.30)
    return float(round(price * ratio))


def build_event(event_type, opp_id, deal):
    """Kafka 로 보낼 영업 이벤트(dict)를 만듭니다. data 에는 DEAL_FIELDS 7개 항목만 담습니다."""
    return {
        "event_id": uuid.uuid4().hex,
        "event_type": event_type,
        "opportunity_id": opp_id,
        "data": {field: deal.get(field) for field in DEAL_FIELDS},
        "event_time": now_str(),
        "source": "simulator",
    }


def day_close_event(date_text):
    """'date_text 날의 영업이 끝났다'는 신호 이벤트 (consumer 가 하루 마감 기록을 남김)"""
    return {
        "event_id": uuid.uuid4().hex,
        "event_type": "DAY_CLOSE",
        "opportunity_id": None,
        "data": {"date": date_text},
        "event_time": now_str(),
        "source": "simulator",
    }


def new_deal_event(conn):
    """새 영업 건 등록 이벤트 (아직 접촉 전이라 고객사/날짜/금액은 비어 있음)"""
    deal = {
        "sales_agent": random_pick(conn, "sales_agent"),
        "product": random_pick(conn, "product"),
        "account": None,
        "deal_stage": "Prospecting",
        "engage_date": None,
        "close_date": None,
        "close_value": None,
    }
    return build_event("CREATE", uuid.uuid4().hex[:8].upper(), deal)


def make_event(conn, sim_today):
    """무작위로 영업 이벤트 하나를 만들어 돌려줍니다. sim_today 는 '가상의 오늘'(datetime)."""
    today = sim_today.strftime("%Y-%m-%d")
    dice = random.random()

    if dice < 0.30:
        return new_deal_event(conn)

    if dice < 0.65:
        # Prospecting -> Engaging
        deal = pick_prospecting_deal(conn)
        if deal:
            deal["deal_stage"] = "Engaging"
            deal["engage_date"] = today
            if not deal["account"]:
                deal["account"] = random_pick(conn, "account")
            return build_event("UPDATE", deal["opportunity_id"], deal)
    else:
        # Engaging -> Won 또는 Lost
        abnormal = random.random() < SIM_ABNORMAL_RATE
        abnormal_kind = random.choice(["price", "duration"]) if abnormal else None

        deal = pick_engaging_deal(conn, today, old=(abnormal_kind == "duration"))
        if deal:
            if not deal["account"]:
                deal["account"] = random_pick(conn, "account")
            deal["engage_date"] = deal["engage_date"] or today
            deal["close_date"] = today
            if abnormal or random.random() < 0.65:         # 이상 계약은 Won 으로만 만듭니다
                deal["deal_stage"] = "Won"
                deal["close_value"] = make_close_value(conn, deal["product"], abnormal_kind == "price")
            else:
                deal["deal_stage"] = "Lost"
                deal["close_value"] = 0.0          # 실제 데이터에서도 Lost 는 금액 0
            return build_event("UPDATE", deal["opportunity_id"], deal)

    # 대상이 되는 영업 건이 없으면 신규 등록으로 대신합니다.
    return new_deal_event(conn)


def events_for_day(sim_today, factors, events_per_day):
    """
    그날 보낼 이벤트 수. 분기 안의 달(1/2/3번째)에 따른 비율(factors)에 약간의 무작위 변동을 줍니다.
    """
    base = events_per_day * factors[month_in_quarter(sim_today)]
    return max(5, round(base * random.uniform(0.75, 1.25)))


def simulate_day(send, conn, sim_today, factors, events_per_day, day_seconds, sleep=time.sleep):
    """
    가상의 하루를 진행합니다. day_seconds 초 동안 이벤트를 고르게 나눠 보내고, 마지막에 DAY_CLOSE 를 보냅니다.
    send 는 이벤트(dict) 하나를 Kafka 로 보내는 함수입니다. (테스트에서 바꿔 끼울 수 있게 매개변수로 받음)
    """
    count = events_for_day(sim_today, factors, events_per_day)
    interval = day_seconds / count
    date_text = sim_today.strftime("%Y-%m-%d")
    print(f"[가상 {date_text}] 하루 시작: 이벤트 {count}개를 {interval:.2f}초 간격으로 보냅니다.")

    started = time.time()
    for i in range(count):
        event = make_event(conn, sim_today)
        send(event)
        print(f"  [전송] {event['event_type']} {event['opportunity_id']} -> {event['data']['deal_stage']}")
        # 시작 시각 기준으로 다음 전송 시각을 계산해 시간이 조금씩 밀리지 않게 합니다.
        wait = started + (i + 1) * interval - time.time()
        if wait > 0:
            sleep(wait)

    send(day_close_event(date_text))
    print(f"[가상 {date_text}] 하루 끝: DAY_CLOSE 전송")


class _Stop(Exception):
    """시뮬레이터를 멈출 때 send() 안에서 던지는 신호 (오류가 아님)"""


class SimController:
    """
    시뮬레이터를 백그라운드 스레드로 켜고 끄는 도우미. (app.py 가 사용)
    시작할 때마다: 지금 DB 의 '오늘'(get_today) 다음 날부터 가상 하루씩 진행합니다.
    """

    def __init__(self):
        self.thread = None
        self.stop_flag = threading.Event()
        self.sim_date = None            # 지금 진행 중인 가상 날짜 (화면 표시용)
        self.message = ""

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def status(self):
        return {"running": self.running(), "sim_date": self.sim_date, "message": self.message}

    def start(self, seconds_per_day=SIM_SECONDS_PER_DAY, events_per_day=SIM_EVENTS_PER_DAY):
        if self.running():
            return False, "이미 실행 중입니다."
        if not kafka_is_up():
            self.message = f"Kafka 서버({KAFKA_SERVER})에 연결할 수 없습니다. Kafka를 먼저 실행하세요."
            return False, self.message
        self.stop_flag.clear()
        self.message = ""
        self.thread = threading.Thread(target=self._run, args=(seconds_per_day, events_per_day),
                                       name="simulator", daemon=True)
        self.thread.start()
        return True, "시뮬레이터를 시작했습니다."

    def stop(self):
        self.stop_flag.set()
        if self.thread is not None:
            self.thread.join(timeout=10)
        return True, "시뮬레이터를 멈췄습니다."

    def _run(self, seconds_per_day, events_per_day):
        producer = KafkaProducer(
            bootstrap_servers=KAFKA_SERVER,
            value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
        )

        def send(event):
            if self.stop_flag.is_set():
                raise _Stop()
            producer.send(KAFKA_TOPIC, value=event)
            producer.flush()

        def sleep(seconds):                      # 멈추기 신호가 오면 바로 깨어나는 sleep
            self.stop_flag.wait(seconds)

        conn = get_conn()
        last_date = get_today(conn)                                      # 지금까지의 마지막 날짜 (처음엔 2017-12-31)
        sim_today = datetime.strptime(last_date, "%Y-%m-%d") + timedelta(days=1)
        factors = season_factors(daily_revenue(conn))
        print(f"[시뮬레이터] 시작: 가상 날짜 {sim_today:%Y-%m-%d} 부터, 실제 {seconds_per_day:g}초 = 가상의 하루")
        try:
            while True:
                self.sim_date = sim_today.strftime("%Y-%m-%d")
                simulate_day(send, conn, sim_today, factors, events_per_day, seconds_per_day, sleep=sleep)
                sim_today += timedelta(days=1)
        except _Stop:
            print("[시뮬레이터] 멈춤")
        except Exception as e:
            self.message = f"시뮬레이터 오류: {e}"
            print("[시뮬레이터] 오류:", e)
        finally:
            producer.close()


def main():
    print("이 버전은 시뮬레이터가 웹 서버(app.py) 안에서 함께 실행됩니다. (DB 연결을 같이 쓰기 위해)")
    print("-> python app.py --sim   (또는 화면의 [시뮬레이터] 버튼)")


if __name__ == "__main__":
    main()
