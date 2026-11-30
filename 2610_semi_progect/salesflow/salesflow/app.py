# app.py
# ------------------------------------------------------------
# SalesFlow 웹 서버 (Flask)
#
#   화면(HTML)   /          메인 대시보드 (매출·마진, 매출 예측 검증(2017년 실제 데이터), 월별 추이, 단계별, 담당자별, 상품별)
#                /deals     영업 목록 (고객사 분석 차트, 기간·지역·팀·담당자 필터, 금액 정렬, CSV 내려받기, 등록/수정)
#                /history   변경 이력 (검색, 기간 필터)
#                /alerts    영업 알림 (계약 이상 / 계약 실패 / 장기 미진행, 확인 처리)
#   데이터(JSON) /api/...   화면이 Ajax($.ajax)로 호출하는 주소들
#
# 중요: 영업 건을 등록/수정할 때 DB에 직접 쓰지 않습니다.
#       -> 이벤트를 만들어 Kafka 로 보내기만 하고,
#       -> DB 반영은 consumer.py 가 담당합니다.
#       예외: 알림 '확인' 표시는 화면 상태일 뿐이라 DB에 바로 씁니다.
#
# 이 버전은 SQLite 파일 DB(salesflow.db)를 씁니다.
#       처음 켤 때 DB 파일이 없으면 CSV 로 만들고, 이후에는 파일에 쌓인 데이터를 그대로 이어서 씁니다.
#       consumer(와 선택적으로 시뮬레이터)는 같은 프로그램 안의 스레드로 함께 실행합니다.
#
# 금액 단위는 달러($)입니다. (원본 데이터의 close_value, sales_price 가 달러)
#
# 실행:  python app.py          ->  http://127.0.0.1:5555
#        python app.py --sim    (시뮬레이터도 바로 시작)
#        python app.py --reset  (DB 를 CSV 상태로 초기화한 뒤 시작 - 시연 직전에 사용)
# ------------------------------------------------------------
import argparse
import csv
import io
import json
import math
import sqlite3
import uuid
from datetime import datetime

import joblib
from flask import Flask, render_template, request, jsonify, Response
from kafka import KafkaProducer

from config import (SIM_SECONDS_PER_DAY, SIM_EVENTS_PER_DAY, KAFKA_SERVER, KAFKA_TOPIC, ANOMALY_MODEL_PATH, FORECAST_MODEL_PATH, STAGES,
                    DEAL_FIELDS, WEB_PORT, PAGE_SIZE, HISTORY_PAGE_SIZE)
import consumer
import db
from db import get_conn, get_today
from producer_sim import SimController
from ml_features import daily_revenue, period_bounds, add_days, PERIODS
from utils import now_str, is_changed, kafka_is_up

app = Flask(__name__)
sim = SimController()          # 시뮬레이터 켜기/끄기 (producer_sim.py)


@app.errorhandler(sqlite3.OperationalError)
def db_not_ready(e):
    """DB 오류가 나면 알기 쉬운 메시지를 돌려줍니다."""
    print("[DB 오류]", e)
    return jsonify({"ok": False, "message": "DB 오류가 발생했습니다. app.py 를 다시 실행해 보세요."}), 500


# ============================================================
# 준비: 모델이 알려 주는 기준값 읽기
# ============================================================
def load_stall_days():
    """장기 미진행 기준 날수 (train_model.py 가 계산해서 저장해 둔 값)"""
    try:
        return joblib.load(ANOMALY_MODEL_PATH)["stall_days"]
    except Exception:
        print("[알림] 이상 탐지 모델 파일이 없어 장기 미진행 기준을 120일로 사용합니다. (python train_model.py 를 먼저 실행하세요)")
        return 120


def load_forecast_info():
    """
    매출 예측 모델 파일 (train_forecast.py 가 저장). 화면에는 그 안의 '2017년 검증 결과'를 보여 줍니다.
    없거나 예전 버전(검증 결과가 없는 파일)이면 None -> 화면에 안내만 표시
    """
    try:
        info = joblib.load(FORECAST_MODEL_PATH)
    except Exception:
        print("[알림] 매출 예측 모델 파일이 없습니다. (python train_forecast.py 를 실행하세요)")
        return None
    if info.get("version") != 3:
        print("[알림] 예전 버전의 매출 예측 모델 파일입니다. python train_forecast.py 를 다시 실행하세요.")
        return None
    return info


STALL_DAYS = load_stall_days()
FORECAST_INFO = load_forecast_info()


# ============================================================
# 도우미 함수
# ============================================================
def to_int(value, default):
    """문자열을 정수로 바꿉니다. 바꿀 수 없으면 default 를 돌려줍니다."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def to_date_text(text):
    """'2017-5-1', '2017/05/01', '2017.5.1' 같은 입력을 '2017-05-01' 로 정리합니다. 날짜가 아니면 None."""
    for date_format in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):      # 2017/05/01 같은 형식도 허용
        try:
            return datetime.strptime(str(text).strip(), date_format).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


def exists(conn, table, column, value):
    """테이블에 해당 값이 있는지 확인합니다. (table, column 은 코드 안에서 정한 이름만 사용)"""
    row = conn.execute(f"SELECT 1 FROM {table} WHERE {column} = ?", (value,)).fetchone()
    return row is not None


def error_response(message, status=400):
    return jsonify({"ok": False, "message": message}), status


# ============================================================
# 입력 검증 (문제 기록 D-07: 서버에서도 반드시 검사한다)
# ============================================================
def validate_deal(form, conn):
    """
    화면에서 온 값을 검사하고 정리합니다.
    반환값: (정리된 dict, 오류 메시지)  -> 오류가 없으면 오류 메시지는 None
    """

    def text(key):
        value = form.get(key)
        value = "" if value is None else str(value).strip()
        return value if value else None      # 빈 문자열은 None 으로

    deal = {key: text(key) for key in DEAL_FIELDS}
    stage = deal["deal_stage"]

    # 1) 선택 항목이 목록에 있는 값인지
    if stage not in STAGES:
        return None, "영업 단계를 선택하세요. (Prospecting / Engaging / Won / Lost)"
    if deal["sales_agent"] is None or not exists(conn, "sales_agents", "sales_agent", deal["sales_agent"]):
        return None, "영업 담당자를 목록에서 선택하세요."
    if deal["product"] is None or not exists(conn, "products", "product", deal["product"]):
        return None, "상품을 목록에서 선택하세요."
    if deal["account"] is not None and not exists(conn, "accounts", "account", deal["account"]):
        return None, "고객사를 목록에서 선택하세요."

    # 2) 날짜 형식
    for key, label in (("engage_date", "영업 시작일"), ("close_date", "계약일")):
        if deal[key] is not None:
            deal[key] = to_date_text(deal[key])
            if deal[key] is None:
                return None, f"{label}은 YYYY-MM-DD 형식이어야 합니다."

    # 2-1) 가상 '오늘'보다 미래 날짜는 막습니다. (D-28: 미래 날짜 한 건이 '오늘'을 끌고 가서 예측 차트가 $0 으로 채워짐)
    today = get_today(conn)
    for key, label in (("engage_date", "영업 시작일"), ("close_date", "계약일")):
        if deal[key] is not None and deal[key] > today:
            return None, f"{label}은 현재 가상 날짜({today})보다 늦을 수 없습니다."

    # 3) 금액
    if deal["close_value"] is not None:
        try:
            value = float(str(deal["close_value"]).replace(",", "").replace("$", ""))   # '4,800' '$4800' 도 허용
        except ValueError:
            return None, "계약 금액은 숫자로 입력하세요."
        if not math.isfinite(value) or value < 0:
            return None, "계약 금액은 0 이상의 숫자여야 합니다."
        deal["close_value"] = value

    # 4) 영업 단계별 규칙 (실제 데이터의 특징과 같은 규칙)
    if stage == "Prospecting":
        # 아직 접촉 전: 날짜와 금액은 비워 둡니다.
        deal["engage_date"] = None
        deal["close_date"] = None
        deal["close_value"] = None

    elif stage == "Engaging":
        if deal["engage_date"] is None:
            return None, "Engaging 단계는 영업 시작일이 필요합니다."
        deal["close_date"] = None
        deal["close_value"] = None

    else:   # Won, Lost
        if deal["account"] is None:
            return None, f"{stage} 단계는 고객사가 필요합니다."
        if deal["engage_date"] is None:
            return None, f"{stage} 단계는 영업 시작일이 필요합니다."
        if deal["close_date"] is None:
            return None, f"{stage} 단계는 계약일이 필요합니다."
        if deal["close_date"] < deal["engage_date"]:      # 'YYYY-MM-DD' 문자열은 그대로 비교해도 날짜 순서와 같음
            return None, "계약일은 영업 시작일보다 빠를 수 없습니다."
        if stage == "Won":
            if not deal["close_value"]:                   # None 이거나 0 이면
                return None, "Won 단계는 0보다 큰 계약 금액이 필요합니다."
        else:
            deal["close_value"] = 0.0                     # Lost 는 금액 0 (원본 데이터와 같음)

    return deal, None


# ============================================================
# Kafka 로 이벤트 보내기
# ============================================================
producer = None      # 처음 필요할 때 한 번만 만들어 재사용


def get_producer():
    global producer
    if producer is None:
        producer = KafkaProducer(
            bootstrap_servers=KAFKA_SERVER,
            value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode("utf-8"),
        )
    return producer


def make_event(event_type, opp_id, deal, source):
    return {
        "event_id": uuid.uuid4().hex,
        "event_type": event_type,
        "opportunity_id": opp_id,
        "data": deal,
        "event_time": now_str(),
        "source": source,
    }


def publish(events):
    """
    이벤트 여러 개를 Kafka 로 보냅니다.
    성공하면 None, 실패하면 (화면에 돌려줄 JSON 응답, 상태 코드) 를 돌려줍니다.
    """
    if not kafka_is_up():
        return error_response("Kafka 서버에 연결할 수 없습니다. Kafka가 켜져 있는지 확인하세요.", 503)
    try:
        kafka = get_producer()
        futures = [kafka.send(KAFKA_TOPIC, value=event) for event in events]
        kafka.flush(timeout=10)                 # 모두 보낼 때까지 최대 10초
        for future in futures:
            future.get(timeout=5)               # 하나씩 전송 결과 확인 (실패하면 여기서 오류)
    except Exception as e:
        return error_response(f"Kafka 전송에 실패했습니다: {e}", 500)
    return None


def send_event(event_type, opp_id, deal):
    """CREATE/UPDATE 이벤트 하나를 보내고, 화면에 돌려줄 JSON 응답을 만듭니다."""
    failure = publish([make_event(event_type, opp_id, deal, "web")])
    if failure:
        return failure
    # 202 = 접수됨 (실제 DB 반영은 consumer 가 잠시 후에 처리)
    return jsonify({"ok": True, "message": "접수되었습니다. 잠시 후 반영됩니다.", "opportunity_id": opp_id}), 202


# ============================================================
# 화면 (HTML)
# ============================================================
@app.route("/")
def dashboard_page():
    return render_template("dashboard.html")


@app.route("/deals")
def deals_page():
    return render_template("deals.html")


@app.route("/history")
def history_page():
    return render_template("history.html")


@app.route("/alerts")
def alerts_page():
    return render_template("alerts.html")


# ============================================================
# 대시보드용 API (GET) - 화면이 3초마다 $.ajax 로 호출합니다
# ============================================================
@app.route("/api/summary")
def api_summary():
    """상단 숫자 카드 + 단계별 건수"""
    conn = get_conn()
    rows = conn.execute("SELECT deal_stage, COUNT(*) AS cnt FROM deals GROUP BY deal_stage").fetchall()
    counts = {row["deal_stage"]: row["cnt"] for row in rows}
    stages = [{"stage": s, "count": counts.get(s, 0)} for s in STAGES]     # 진행 순서대로 정렬

    revenue = conn.execute("SELECT COALESCE(SUM(close_value), 0) FROM deals WHERE deal_stage = 'Won'").fetchone()[0]
    won = counts.get("Won", 0)
    lost = counts.get("Lost", 0)
    win_rate = round(won / (won + lost) * 100, 1) if (won + lost) else 0     # 승률 = 성공 ÷ (성공 + 실패)

    # 마진 = 계약 금액 - 상품 원가 (Won 건 기준, 원가는 data/product_costs.csv 의 가상 값)
    cost = conn.execute("""
        SELECT COALESCE(SUM(p.cost), 0) FROM deals d JOIN products p ON p.product = d.product
        WHERE d.deal_stage = 'Won' AND d.close_value IS NOT NULL AND p.cost IS NOT NULL
    """).fetchone()[0]
    margin = revenue - cost
    margin_rate = round(margin / revenue * 100, 1) if revenue else 0      # 평균 마진율 = 전체 마진 ÷ 전체 매출

    result = {
        "total": sum(counts.values()),
        "won": won,
        "lost": lost,
        "open": counts.get("Prospecting", 0) + counts.get("Engaging", 0),
        "revenue": revenue,
        "cost": cost,
        "margin": margin,
        "margin_rate": margin_rate,
        "win_rate": win_rate,
        "stages": stages,
        "today": get_today(conn),
        "server_time": now_str(),
    }
    conn.close()
    return jsonify(result)


@app.route("/api/monthly")
def api_monthly():
    """월별 계약 매출 (Won 이고 계약일, 금액이 있는 건만 / 문제 기록 D-03)"""
    conn = get_conn()
    rows = conn.execute("""
        SELECT substr(close_date, 1, 7) AS month, SUM(close_value) AS revenue, COUNT(*) AS cnt
        FROM deals
        WHERE deal_stage = 'Won' AND close_date IS NOT NULL AND close_value IS NOT NULL
        GROUP BY month
        ORDER BY month
    """).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/agents")
def api_agents():
    """담당자별 성과 TOP 10 (계약 매출 순) + 지역, 성공/실패 건수, 승률"""
    conn = get_conn()
    rows = conn.execute("""
        SELECT d.sales_agent, a.regional_office,
               SUM(CASE WHEN d.deal_stage = 'Won' THEN d.close_value ELSE 0 END) AS revenue,
               SUM(d.deal_stage = 'Won') AS won,
               SUM(d.deal_stage = 'Lost') AS lost
        FROM deals d
        LEFT JOIN sales_agents a ON a.sales_agent = d.sales_agent
        GROUP BY d.sales_agent
        ORDER BY revenue DESC
        LIMIT 10
    """).fetchall()
    conn.close()
    result = []
    for r in rows:
        item = dict(r)
        finished = item["won"] + item["lost"]
        item["win_rate"] = round(item["won"] / finished * 100, 1) if finished else 0
        result.append(item)
    return jsonify(result)


@app.route("/api/products")
def api_products():
    """
    상품별 계약 매출과 마진 (Won 건)
      마진 = 계약 금액 합계 - (원가 x 계약 건수),  마진율 = 마진 ÷ 계약 금액
    상품 순서는 '정가 높은 순'으로 항상 같게 돌려줍니다. (화면에서 상품마다 같은 색을 쓰기 위함)
    """
    conn = get_conn()
    rows = conn.execute("""
        SELECT p.product, p.sales_price, p.cost,
               COUNT(d.opportunity_id) AS cnt,
               COALESCE(SUM(d.close_value), 0) AS revenue
        FROM products p
        LEFT JOIN deals d ON d.product = p.product AND d.deal_stage = 'Won' AND d.close_value IS NOT NULL
        GROUP BY p.product
        ORDER BY p.sales_price DESC
    """).fetchall()
    conn.close()
    result = []
    for r in rows:
        item = dict(r)
        if item["cost"] is None:
            item["margin"] = item["margin_rate"] = None              # 원가가 없는 상품
        else:
            item["margin"] = item["revenue"] - item["cost"] * item["cnt"]
            item["margin_rate"] = round(item["margin"] / item["revenue"] * 100, 1) if item["revenue"] else None
        result.append(item)
    return jsonify(result)


@app.route("/api/analysis")
def api_analysis():
    """
    고객사 분석 (영업 목록 페이지 상단 차트): Won 건의 계약 매출
      업종별 / 고객사 소재 국가별 : 상위 7개 + 나머지는 '기타' 로 묶음 (색이 8개를 넘지 않게)
      고객사별                    : 상위 8개
    """
    conn = get_conn()

    def group_by(column):
        # column 은 아래에서 코드로 정한 값만 들어오므로 안전합니다.
        rows = conn.execute(f"""
            SELECT {column} AS name, SUM(d.close_value) AS revenue, COUNT(*) AS cnt
            FROM deals d
            JOIN accounts a ON a.account = d.account
            WHERE d.deal_stage = 'Won' AND d.close_value IS NOT NULL
            GROUP BY {column}
            ORDER BY revenue DESC
        """).fetchall()
        return [dict(r) for r in rows]

    def top_with_others(items, keep):
        if len(items) <= keep + 1:
            return items
        others = items[keep:]
        return items[:keep] + [{"name": f"기타 ({len(others)}개)", "revenue": sum(i["revenue"] for i in others),
                                "cnt": sum(i["cnt"] for i in others), "is_other": True}]

    result = {
        "sectors": top_with_others(group_by("a.sector"), 7),
        "countries": top_with_others(group_by("a.office_location"), 7),
        "accounts": group_by("a.account")[:8],
    }
    conn.close()
    return jsonify(result)


@app.route("/api/forecast")
def api_forecast():
    """
    매출 예측 검증 (?period=week 주 단위 / month 월 단위)  - 2017년 실제 데이터만 사용 (문제 기록 D-32)
      timeline : 첫 수주 계약일(2017-03-01) ~ 실제 데이터 마지막 날(2017-12-31)의 기간별 실제 하루 평균 매출
                 + 검증 기간(10~12월)에는 모델 예측, 단순 예측, 예상 범위
      metrics  : 검증 기간의 평균 오차 (모델 vs 단순 예측) 와 예상 범위 적중률
    예측값은 train_forecast.py 가 '각 기간 직전까지의 데이터로만 학습한 모델'로 미리 계산해 저장한 값입니다.
    시뮬레이터가 만든 2018년 이후 매출은 쓰지 않습니다.
    """
    period = request.args.get("period", "week")
    if period not in PERIODS:
        period = "week"
    info = FORECAST_INFO
    if info is None:
        return jsonify({"period": period, "available": False,
                        "message": "python train_forecast.py 를 실행한 뒤 app.py 를 다시 켜면 표시됩니다."})

    real_end = info["trained_until"]                      # 실제 데이터의 마지막 날 (2017-12-31)
    conn = get_conn()
    first_day = conn.execute(
        "SELECT MIN(close_date) FROM deals WHERE deal_stage = 'Won' AND close_date IS NOT NULL").fetchone()[0]
    series = daily_revenue(conn, upto=real_end)
    conn.close()

    tests = {r["start"]: r for r in info[period]["backtest"]}
    timeline = []
    start, end = period_bounds(first_day, period)
    while start <= real_end:
        part = series[(series.index >= start) & (series.index <= min(end, real_end))]
        t = tests.get(start)
        timeline.append({
            "start": max(start, first_day), "end": end,        # 첫 주는 월요일이 아니라 첫 계약일부터 표시
            "actual": float(part.mean()) if len(part) else None,
            "is_test": t is not None,
            "predicted": t["predicted"] if t else None,
            "baseline": t["baseline"] if t else None,
            "low": t["low"] if t else None,
            "high": t["high"] if t else None,
        })
        start, end = period_bounds(add_days(end, 1), period)

    rows = info[period]["backtest"]
    n = len(rows)
    actual_mean = sum(r["actual"] for r in rows) / n
    model_mae = sum(abs(r["predicted"] - r["actual"]) for r in rows) / n
    base_mae = sum(abs(r["baseline"] - r["actual"]) for r in rows) / n
    inside = sum(1 for r in rows if r["low"] <= r["actual"] <= r["high"])
    return jsonify({
        "period": period,
        "available": True,
        "test_from": rows[0]["start"],
        "test_to": rows[-1]["end"],
        "timeline": timeline,
        "metrics": {
            "count": n,
            "model_mae": model_mae, "baseline_mae": base_mae,
            "model_pct": round(model_mae / actual_mean * 100, 1),
            "baseline_pct": round(base_mae / actual_mean * 100, 1),
            "range_hit_rate": round(inside / n * 100, 1),
        },
    })


@app.route("/api/history/search")
def api_history_search():
    """변경 이력 검색 (?q=&date_from=&date_to=&change_type=&field=&page=) - 변경 이력 페이지용"""
    q = request.args.get("q", "").strip()
    change_type = request.args.get("change_type", "").strip()
    field = request.args.get("field", "").strip()
    page = max(to_int(request.args.get("page"), 1), 1)

    date_from = date_to = None
    if request.args.get("date_from"):
        date_from = to_date_text(request.args["date_from"])
        if date_from is None:
            return error_response("시작 날짜 형식이 올바르지 않습니다.")
    if request.args.get("date_to"):
        date_to = to_date_text(request.args["date_to"])
        if date_to is None:
            return error_response("종료 날짜 형식이 올바르지 않습니다.")
    if date_from and date_to and date_from > date_to:
        return error_response("시작 날짜가 종료 날짜보다 늦습니다.")

    where = "WHERE 1=1"
    params = []
    if q:
        where += " AND (h.opportunity_id LIKE ? OR d.account LIKE ? OR d.sales_agent LIKE ? OR d.product LIKE ?)"
        params += [f"%{q}%"] * 4
    if change_type in ("CREATE", "UPDATE"):
        where += " AND h.change_type = ?"
        params.append(change_type)
    if field in ["record"] + DEAL_FIELDS:
        where += " AND h.field_name = ?"
        params.append(field)
    if date_from:
        where += " AND substr(h.changed_at, 1, 10) >= ?"
        params.append(date_from)
    if date_to:
        where += " AND substr(h.changed_at, 1, 10) <= ?"
        params.append(date_to)

    conn = get_conn()
    base = f"FROM deal_history h LEFT JOIN deals d ON d.opportunity_id = h.opportunity_id {where}"
    total = conn.execute(f"SELECT COUNT(*) {base}", params).fetchone()[0]
    pages = max(math.ceil(total / HISTORY_PAGE_SIZE), 1)
    page = min(page, pages)
    rows = conn.execute(f"""
        SELECT h.id, h.opportunity_id, h.change_type, h.field_name, h.old_value, h.new_value, h.changed_at,
               d.account, d.product, d.sales_agent
        {base}
        ORDER BY h.id DESC
        LIMIT ? OFFSET ?
    """, params + [HISTORY_PAGE_SIZE, (page - 1) * HISTORY_PAGE_SIZE]).fetchall()
    conn.close()
    return jsonify({"total": total, "page": page, "pages": pages, "rows": [dict(r) for r in rows]})


ALERT_TYPES = ("ANOMALY", "LOST")      # ANOMALY = 계약 이상, LOST = 계약 실패


@app.route("/api/alerts/summary")
def api_alerts_summary():
    """
    상단 내비게이션 바의 알림(종) 아이콘용 - 모든 페이지가 3초마다 호출합니다.
      unread_count : 아직 확인 안 한 알림 수
      latest       : 확인 안 한 최근 알림 5건
      last_id      : 가장 최근 알림 번호 (화면이 '새로 도착한 알림'을 알아내는 데 사용)
    """
    conn = get_conn()
    unread = conn.execute("SELECT COUNT(*) FROM alerts WHERE is_read = 0").fetchone()[0]
    latest = conn.execute("SELECT * FROM alerts WHERE is_read = 0 ORDER BY id DESC LIMIT 5").fetchall()
    last_id = conn.execute("SELECT COALESCE(MAX(id), 0) FROM alerts").fetchone()[0]
    conn.close()
    return jsonify({"unread_count": unread, "latest": [dict(r) for r in latest], "last_id": last_id})


@app.route("/api/alerts/new")
def api_alerts_new():
    """after_id 보다 번호가 큰(=새로 도착한) 알림. 화면의 팝업(토스트)에 씁니다. (최대 20건)"""
    after_id = to_int(request.args.get("after_id"), 0)
    conn = get_conn()
    rows = conn.execute("SELECT * FROM alerts WHERE id > ? ORDER BY id DESC LIMIT 20", (after_id,)).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/alerts")
def api_alerts():
    """
    영업 알림 목록 - 알림 페이지용 (?type=ANOMALY|LOST &status=unread|all &page=)
    """
    alert_type = request.args.get("type", "").strip()
    status = request.args.get("status", "unread")
    page = max(to_int(request.args.get("page"), 1), 1)

    where = "WHERE 1=1"
    params = []
    if alert_type in ALERT_TYPES:
        where += " AND al.alert_type = ?"
        params.append(alert_type)
    if status != "all":
        where += " AND al.is_read = 0"

    conn = get_conn()
    total = conn.execute(f"SELECT COUNT(*) FROM alerts al {where}", params).fetchone()[0]
    pages = max(math.ceil(total / HISTORY_PAGE_SIZE), 1)
    page = min(page, pages)
    rows = conn.execute(f"""
        SELECT al.*, d.sales_agent, d.close_value
        FROM alerts al LEFT JOIN deals d ON d.opportunity_id = al.opportunity_id
        {where}
        ORDER BY al.id DESC
        LIMIT ? OFFSET ?
    """, params + [HISTORY_PAGE_SIZE, (page - 1) * HISTORY_PAGE_SIZE]).fetchall()

    # 종류별 '확인 안 한' 건수 (페이지 위쪽 숫자 카드용)
    counts = {t: 0 for t in ALERT_TYPES}
    for r in conn.execute("SELECT alert_type, COUNT(*) AS cnt FROM alerts WHERE is_read = 0 GROUP BY alert_type"):
        counts[r["alert_type"]] = r["cnt"]
    conn.close()

    return jsonify({"total": total, "page": page, "pages": pages, "rows": [dict(r) for r in rows],
                    "unread_by_type": counts, "unread_count": sum(counts.values())})


@app.route("/api/alerts/stalled")
def api_alerts_stalled():
    """장기 미진행: Engaging 인데 시작일로부터 STALL_DAYS 일이 넘은 건 (조회할 때마다 계산, 가장 오래된 10건)"""
    conn = get_conn()
    today = get_today(conn)
    stalled_where = ("deal_stage = 'Engaging' AND engage_date IS NOT NULL "
                     "AND julianday(?) - julianday(engage_date) > ?")
    count = conn.execute(f"SELECT COUNT(*) FROM deals WHERE {stalled_where}", (today, STALL_DAYS)).fetchone()[0]
    engaging = conn.execute("SELECT COUNT(*) FROM deals WHERE deal_stage = 'Engaging'").fetchone()[0]
    # ? 는 위에서부터 차례로: SELECT 의 today, WHERE 의 today, STALL_DAYS
    top = conn.execute(f"""
        SELECT opportunity_id, account, product, sales_agent, engage_date,
               CAST(julianday(?) - julianday(engage_date) AS INTEGER) AS days
        FROM deals
        WHERE {stalled_where}
        ORDER BY engage_date ASC
        LIMIT 10
    """, (today, today, STALL_DAYS)).fetchall()
    conn.close()
    return jsonify({"today": today, "stall_days": STALL_DAYS, "count": count, "engaging": engaging,
                    "top": [dict(r) for r in top]})


@app.route("/api/alerts/<int:alert_id>/read", methods=["POST"])
def api_alert_read(alert_id):
    """알림 하나를 '확인함' 으로 표시"""
    conn = get_conn()
    with conn:
        cur = conn.execute("UPDATE alerts SET is_read = 1, read_at = ? WHERE id = ? AND is_read = 0",
                           (now_str(), alert_id))
    conn.close()
    return jsonify({"ok": True, "updated": cur.rowcount})


@app.route("/api/alerts/read_all", methods=["POST"])
def api_alert_read_all():
    """알림을 모두 '확인함' 으로 표시 (?type=ANOMALY 처럼 주면 그 종류만)"""
    alert_type = request.args.get("type", "").strip()
    sql = "UPDATE alerts SET is_read = 1, read_at = ? WHERE is_read = 0"
    params = [now_str()]
    if alert_type in ALERT_TYPES:
        sql += " AND alert_type = ?"
        params.append(alert_type)
    conn = get_conn()
    with conn:
        cur = conn.execute(sql, params)
    conn.close()
    return jsonify({"ok": True, "updated": cur.rowcount})


# ============================================================
# 영업 목록 / 등록 / 수정 API
# ============================================================
# ============================================================
# 시뮬레이터 켜기/끄기 (화면 오른쪽 위 [시뮬레이터] 버튼)
# ============================================================
@app.route("/api/sim", methods=["GET"])
def api_sim_status():
    return jsonify(sim.status())


@app.route("/api/sim/start", methods=["POST"])
def api_sim_start():
    ok, message = sim.start()
    return jsonify({"ok": ok, "message": message, **sim.status()}), (200 if ok else 503)


@app.route("/api/sim/stop", methods=["POST"])
def api_sim_stop():
    ok, message = sim.stop()
    return jsonify({"ok": ok, "message": message, **sim.status()})


@app.route("/api/options")
def api_options():
    """목록 필터와 등록/수정 폼의 선택 목록 (상품은 정가 높은 순 = 화면의 상품 색 순서)"""
    conn = get_conn()
    teams = conn.execute(
        "SELECT sales_agent, manager, regional_office FROM sales_agents ORDER BY regional_office, manager, sales_agent"
    ).fetchall()
    result = {
        "agents": [r[0] for r in conn.execute("SELECT sales_agent FROM sales_agents ORDER BY sales_agent")],
        "products": [r[0] for r in conn.execute("SELECT product FROM products ORDER BY sales_price DESC")],
        "accounts": [r[0] for r in conn.execute("SELECT account FROM accounts ORDER BY account")],
        "teams": [dict(r) for r in teams],       # 지역 -> 매니저(팀) -> 담당자 연결 정보
        "stages": STAGES,
        "today": get_today(conn),
    }
    conn.close()
    return jsonify(result)


# 정렬 방식. 금액 정렬은 금액이 없거나 0 인 건(진행 중, Lost)을 항상 맨 뒤로 보냅니다.
SORTS = {
    "recent": "d.updated_at DESC, COALESCE(d.close_date, d.engage_date, '') DESC, d.opportunity_id",
    "value_desc": "(d.close_value IS NULL OR d.close_value = 0), d.close_value DESC, d.opportunity_id",
    "value_asc": "(d.close_value IS NULL OR d.close_value = 0), d.close_value ASC, d.opportunity_id",
}

DEAL_FROM = "FROM deals d LEFT JOIN sales_agents a ON a.sales_agent = d.sales_agent"


def build_deal_filter(args):
    """
    영업 목록 검색 조건을 SQL 의 WHERE 문장으로 만듭니다. (목록과 CSV 내려받기가 같이 씀)
      q 검색어 / stage 단계 / region 지역 / manager 매니저(팀) / agent 담당자
      date_basis(close_date 또는 engage_date) 기준으로 date_from ~ date_to 기간
    반환값: (WHERE 문장, 값 리스트, 오류 메시지)
    """
    where = "WHERE 1=1"
    params = []

    q = args.get("q", "").strip()
    if q:
        where += " AND (d.opportunity_id LIKE ? OR d.account LIKE ? OR d.sales_agent LIKE ? OR d.product LIKE ?)"
        params += [f"%{q}%"] * 4

    stage = args.get("stage", "").strip()
    if stage in STAGES:
        where += " AND d.deal_stage = ?"
        params.append(stage)

    # 지역 / 매니저 / 담당자 (값은 ? 로 넘기므로 안전)
    for key, column in (("region", "a.regional_office"), ("manager", "a.manager"), ("agent", "d.sales_agent")):
        value = args.get(key, "").strip()
        if value:
            where += f" AND {column} = ?"
            params.append(value)

    # 기간 (직접 지정)
    date_column = "d.engage_date" if args.get("date_basis") == "engage_date" else "d.close_date"
    date_from = date_to = None
    if args.get("date_from", "").strip():
        date_from = to_date_text(args["date_from"])
        if date_from is None:
            return None, None, "시작 날짜 형식이 올바르지 않습니다."
    if args.get("date_to", "").strip():
        date_to = to_date_text(args["date_to"])
        if date_to is None:
            return None, None, "종료 날짜 형식이 올바르지 않습니다."
    if date_from and date_to and date_from > date_to:
        return None, None, "시작 날짜가 종료 날짜보다 늦습니다."
    if date_from:
        where += f" AND {date_column} >= ?"
        params.append(date_from)
    if date_to:
        where += f" AND {date_column} <= ?"
        params.append(date_to)

    return where, params, None


@app.route("/api/deals", methods=["GET"])
def api_deals():
    """영업 목록 (?q=&stage=&region=&manager=&agent=&date_basis=&date_from=&date_to=&sort=&page=)"""
    where, params, error = build_deal_filter(request.args)
    if error:
        return error_response(error)
    page = max(to_int(request.args.get("page"), 1), 1)
    order_by = SORTS.get(request.args.get("sort", "recent"), SORTS["recent"])

    conn = get_conn()
    total = conn.execute(f"SELECT COUNT(*) {DEAL_FROM} {where}", params).fetchone()[0]
    pages = max(math.ceil(total / PAGE_SIZE), 1)
    page = min(page, pages)

    # 기본 정렬: 최근에 수정된 건이 위로. (처음 적재한 건은 수정 시각이 모두 같아서 날짜 순으로 한 번 더 정렬)
    rows = conn.execute(f"""
        SELECT d.*, a.manager, a.regional_office {DEAL_FROM} {where}
        ORDER BY {order_by}
        LIMIT ? OFFSET ?
    """, params + [PAGE_SIZE, (page - 1) * PAGE_SIZE]).fetchall()
    conn.close()

    return jsonify({"total": total, "page": page, "pages": pages, "rows": [dict(r) for r in rows]})


@app.route("/api/deals/<opp_id>", methods=["GET"])
def api_deal_detail(opp_id):
    conn = get_conn()
    row = conn.execute("SELECT * FROM deals WHERE opportunity_id = ?", (opp_id,)).fetchone()
    conn.close()
    if row is None:
        return error_response("영업 건을 찾을 수 없습니다.", 404)
    return jsonify(dict(row))


@app.route("/api/deals", methods=["POST"])
def api_create_deal():
    """신규 등록: 검사 -> Kafka 로 CREATE 이벤트 전송"""
    form = request.get_json(silent=True) or {}
    conn = get_conn()
    deal, error = validate_deal(form, conn)
    conn.close()
    if error:
        return error_response(error)

    opp_id = uuid.uuid4().hex[:8].upper()       # 새 영업 기회 ID (기존 ID 와 비슷한 8자리)
    return send_event("CREATE", opp_id, deal)


@app.route("/api/deals/<opp_id>", methods=["PUT"])
def api_update_deal(opp_id):
    """수정: 검사 -> 바뀐 게 있으면 Kafka 로 UPDATE 이벤트 전송"""
    form = request.get_json(silent=True) or {}
    conn = get_conn()
    old = conn.execute("SELECT * FROM deals WHERE opportunity_id = ?", (opp_id,)).fetchone()
    if old is None:
        conn.close()
        return error_response("영업 건을 찾을 수 없습니다.", 404)

    deal, error = validate_deal(form, conn)
    conn.close()
    if error:
        return error_response(error)

    changed = any(is_changed(old[field], deal[field]) for field in DEAL_FIELDS)
    if not changed:
        return jsonify({"ok": True, "message": "변경된 내용이 없습니다.", "opportunity_id": opp_id})

    return send_event("UPDATE", opp_id, deal)


# ============================================================
# CSV 내려받기 : 현재 검색 조건에 맞는 영업 건 전체를 CSV 로 저장
# ============================================================
CSV_COLUMNS = ["opportunity_id"] + DEAL_FIELDS
CSV_TEXT_COLUMNS = {"opportunity_id", "sales_agent", "product", "account", "deal_stage"}


def csv_safe(value):
    """
    엑셀에서 열 때 '=', '+', '-', '@' 로 시작하는 글자가 수식으로 실행되는 것(CSV 인젝션)을 막기 위해
    앞에 ' 를 붙여서 내보냅니다.
    """
    text = "" if value is None else str(value)
    if text[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


@app.route("/api/export/deals.csv")
def api_export_deals():
    """영업 목록을 CSV 파일로 내려받기 (목록과 같은 검색 조건 사용, 정렬 포함, 전체 페이지)"""
    where, params, error = build_deal_filter(request.args)
    if error:
        return error_response(error)
    order_by = SORTS.get(request.args.get("sort", "recent"), SORTS["recent"])

    conn = get_conn()
    rows = conn.execute(f"SELECT d.* {DEAL_FROM} {where} ORDER BY {order_by}", params).fetchall()
    conn.close()

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(CSV_COLUMNS[:-1] + ["close_value_usd"])      # 금액 열 이름에 단위(달러) 표시
    for r in rows:
        line = []
        for column in CSV_COLUMNS:
            value = r[column]
            if column == "close_value" and value is not None:
                value = int(value) if float(value).is_integer() else value     # 4800.0 -> 4800
            line.append(csv_safe(value) if column in CSV_TEXT_COLUMNS else ("" if value is None else value))
        writer.writerow(line)

    filename = "salesflow_deals_" + datetime.now().strftime("%Y%m%d_%H%M") + ".csv"
    # 맨 앞의 '﻿'(BOM)는 윈도우 엑셀이 한글을 깨뜨리지 않고 열게 해 주는 표시입니다.
    return Response("﻿" + buffer.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{filename}"'})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="SalesFlow 웹 서버 (+ consumer, 시뮬레이터)")
    parser.add_argument("--sim", action="store_true", help="시뮬레이터도 바로 시작")
    parser.add_argument("--seconds-per-day", type=float, default=SIM_SECONDS_PER_DAY,
                        help=f"--sim 일 때 가상의 하루가 실제로 몇 초인지 (기본 {SIM_SECONDS_PER_DAY})")
    parser.add_argument("--reset", action="store_true", help="시작 전에 DB 파일을 지우고 CSV 상태로 초기화")
    args = parser.parse_args()

    if args.reset:
        if not db.delete_db_file():
            print("[오류] DB 파일을 지우지 못했습니다. 다른 터미널에서 app.py 가 켜져 있는지 확인하세요.")
            raise SystemExit(1)
        print("[초기화] DB 파일을 지웠습니다. CSV 에서 다시 만듭니다.")

    _conn = get_conn()             # DB 파일 열기 (없으면 만들고 CSV 채우기)
    print(f"[확인] DB에 영업 건 {_conn.execute('SELECT COUNT(*) FROM deals').fetchone()[0]:,}건이 있습니다. "
          f"(가상 오늘: {get_today(_conn)})")

    consumer.start_background()    # Kafka 이벤트를 받아 DB 에 반영하는 consumer (스레드)
    if args.sim:
        sim.start(seconds_per_day=args.seconds_per_day)

    # debug=True 는 코드를 고치면 서버를 다시 켜 주지만, 그러면 프로그램이 두 번 실행되어 consumer 가 둘이 됩니다.
    # 그래서 use_reloader=False 로 한 번만 실행합니다. (코드를 고치면 직접 껐다 켜세요)
    app.run(host="127.0.0.1", port=WEB_PORT, debug=True, use_reloader=False)
