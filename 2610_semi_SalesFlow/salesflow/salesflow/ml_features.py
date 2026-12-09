# ml_features.py
# ------------------------------------------------------------
# 모델에 넣을 '입력값(특성)'을 만드는 함수 모음입니다.
#
# 학습할 때(train_model.py, train_forecast.py)와 실제로 쓸 때(consumer.py, app.py)가
# 같은 함수를 쓰도록 한 곳에 모아 두었습니다.
# (학습 때와 사용 때 계산 방식이 달라지면 모델이 엉뚱한 결과를 내기 때문입니다.)
#
#   1) 계약 이상 탐지용 특성 : 정가 대비 비율, 영업 기간(일)
#   2) 주/월 매출 예측용 특성 : 최근 7일/28일 하루 평균, 예측하는 기간이 분기 안에서 몇 번째 달인지
# ------------------------------------------------------------
from datetime import datetime, timedelta

import numpy as np
import pandas as pd


# ============================================================
# 1) 계약 이상 탐지
# ============================================================
ANOMALY_FEATURES = ["ratio", "days"]     # 모델 입력 순서 (학습할 때와 똑같아야 함)


def deal_features(close_value, sales_price, engage_date, close_date):
    """
    Won 영업 건 하나에서 (정가 대비 비율, 영업 기간 일수) 를 계산합니다.
    계산에 필요한 값이 비어 있으면 None 을 돌려줍니다.
    """
    if close_value is None or not sales_price or not engage_date or not close_date:
        return None
    days = (datetime.strptime(close_date, "%Y-%m-%d") - datetime.strptime(engage_date, "%Y-%m-%d")).days
    return float(close_value) / sales_price, days


def check_deal_anomaly(info, ratio, days):
    """
    계약 건 하나가 '평소와 다른지' 검사합니다. 두 겹으로 검사합니다.
      1겹) IsolationForest 모델 : 비율과 기간의 '조합'이 평소와 다른지
      2겹) 범위 안전장치        : 학습 데이터에서 한 번도 못 본 범위(최솟값/최댓값 밖)인지
    반환값: (이상 여부 True/False, 이유 문장 리스트)
    """
    x = np.array([[ratio, days]], dtype=float)
    model_flag = info["model"].predict(x)[0] == -1                     # -1 = 이상
    guard_flag = bool(((x[0] < info["guard_low"]) | (x[0] > info["guard_high"])).any())
    if not (model_flag or guard_flag):
        return False, []

    # 이유 설명: '평소 범위(1%~99%)' 밖인 항목을 찾아서 문장으로 만듭니다.
    reasons = []
    r_low, r_high = info["typical_low"][0], info["typical_high"][0]
    d_low, d_high = info["typical_low"][1], info["typical_high"][1]
    if ratio < r_low or ratio > r_high:
        reasons.append(f"계약 금액이 정가의 {ratio * 100:.0f}% (평소 {r_low * 100:.0f}~{r_high * 100:.0f}%)")
    if days < d_low or days > d_high:
        reasons.append(f"영업 기간 {days}일 (평소 {d_low:.0f}~{d_high:.0f}일)")
    if not reasons:      # 항목 하나하나는 평소 범위인데 조합이 이상한 경우
        reasons.append(f"비율 {ratio * 100:.0f}%와 기간 {days}일의 조합이 평소와 다름")
    return True, reasons


# ============================================================
# 2) 주 / 월 매출 예측
#    "기준일까지의 매출을 보고, 다음 기간(주: 7일, 월: 30일)의 '하루 평균 매출'을 맞힌다"
#    하루 매출은 변동이 너무 커서(D-15), 기간 평균을 예측하면 훨씬 안정적입니다.
#      주 단위: 일요일이 끝날 때 다음 주(월~일)를 예측
#      월 단위: 그 달의 마지막 날이 끝날 때 다음 달을 예측 (학습은 '다음 30일'로, 달 길이 28~31일과 거의 같음)
# ============================================================
FORECAST_FEATURES = ["최근 7일 평균", "최근 28일 평균",
                     "분기 1번째 달", "분기 2번째 달", "분기 3번째 달"]
EXTRA_FEATURES = ["지난 분기 같은 시기 평균"]     # 파생 피처 (extra=True 일 때만 추가, D-33)
SEASON_LAG_DAYS = 91                             # 한 분기 = 약 91일
MIN_HISTORY_DAYS = 28        # 예측하려면 최소한 이만큼의 과거 매출이 필요
PERIODS = ("week", "month")
HORIZON_DAYS = {"week": 7, "month": 30}     # 학습할 때 '다음 며칠'을 맞힐지
WEEK_DAYS = 7


def month_in_quarter(date):
    """분기 안에서 몇 번째 달인지 (1~3). 1,4,7,10월 = 1 / 2,5,8,11월 = 2 / 3,6,9,12월 = 3"""
    return (date.month - 1) % 3 + 1


def daily_revenue(conn, upto=None):
    """
    DB 에서 '하루 단위 매출' (Won 건의 계약 금액을 계약일별로 합산) 을 pandas Series 로 만듭니다.
    매출이 없는 날은 0 으로 채워서 날짜가 빠짐없이 이어지게 합니다.
    upto('2018-01-05' 같은 글자) 를 주면 그 날짜까지로 맞춥니다. (그날 매출이 없으면 0 으로 이어 붙임)
    """
    rows = conn.execute("""
        SELECT close_date, SUM(close_value) AS revenue
        FROM deals
        WHERE deal_stage = 'Won' AND close_date IS NOT NULL AND close_value IS NOT NULL
        GROUP BY close_date
    """).fetchall()
    if not rows:
        return pd.Series(dtype=float)
    series = pd.Series({pd.Timestamp(r["close_date"]): float(r["revenue"]) for r in rows}).sort_index()
    last_day = pd.Timestamp(upto) if upto else series.index.max()
    series = series[series.index <= last_day]
    return series.reindex(pd.date_range(series.index.min(), last_day), fill_value=0.0)


def week_start_of(date_text):
    """그 날짜가 속한 주의 월요일. '2018-01-03'(수) -> '2018-01-01'(월)"""
    d = datetime.strptime(date_text, "%Y-%m-%d")
    return (d - timedelta(days=d.weekday())).strftime("%Y-%m-%d")


def add_days(date_text, days):
    """'2018-01-01' + 6 -> '2018-01-07'"""
    return (datetime.strptime(date_text, "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d")


def period_bounds(date_text, period):
    """
    그 날짜가 속한 기간의 (첫날, 마지막 날).
      week : '2018-01-03'(수) -> ('2018-01-01'(월), '2018-01-07'(일))
      month: '2018-02-10'     -> ('2018-02-01', '2018-02-28')
    """
    d = datetime.strptime(date_text, "%Y-%m-%d")
    if period == "week":
        start = d - timedelta(days=d.weekday())
        end = start + timedelta(days=6)
    else:
        start = d.replace(day=1)
        end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)    # 다음 달 1일의 하루 전
    return start.strftime("%Y-%m-%d"), end.strftime("%Y-%m-%d")


def forecast_features(series, origin, period, extra=False):
    """
    origin(기준일)까지의 매출로 '다음 기간'을 예측할 입력값 한 줄을 만듭니다.
    origin 다음 날부터의 매출은 쓰지 않습니다. (미래 정보를 몰래 쓰면 안 되기 때문)
    extra=True 이면 파생 피처 '지난 분기 같은 시기 평균'을 하나 더 붙입니다. (D-33)
      = 예측하려는 기간을 91일(한 분기) 앞으로 옮긴 기간의 하루 평균 매출
        예) 10월 첫 주를 예측할 때 -> 7월 첫 주쯤의 매출. 분기마다 비슷한 흐름이 반복되는 데이터라서 도움이 됨
    """
    origin = pd.Timestamp(origin)
    history = series[series.index <= origin]
    if len(history) < MIN_HISTORY_DAYS:
        return None
    middle = origin + pd.Timedelta(days=HORIZON_DAYS[period] // 2 + 1)   # 예측하는 기간의 가운데 날
    miq = month_in_quarter(middle)
    row = [
        history.iloc[-7:].mean(),            # 최근 7일 하루 평균 (= 지난주 평균)
        history.iloc[-28:].mean(),           # 최근 28일 하루 평균 (= 최근 4주 평균)
        1.0 if miq == 1 else 0.0,
        1.0 if miq == 2 else 0.0,
        1.0 if miq == 3 else 0.0,
    ]
    if extra:
        days = HORIZON_DAYS[period]
        start = origin - pd.Timedelta(days=SEASON_LAG_DAYS)             # 한 분기 전 같은 시점
        last_quarter = history[(history.index > start) & (history.index <= start + pd.Timedelta(days=days))]
        # 데이터 첫 분기라서 한 분기 전 기록이 없으면 최근 28일 평균으로 대신 채움 (결측 보간)
        row.append(last_quarter.mean() if len(last_quarter) else history.iloc[-28:].mean())
    return row


def forecast_target(series, origin, period):
    """정답: origin 다음 날부터 HORIZON_DAYS 일의 하루 평균 매출. 그만큼의 날짜가 다 없으면 None"""
    origin = pd.Timestamp(origin)
    days = HORIZON_DAYS[period]
    part = series[(series.index > origin) & (series.index <= origin + pd.Timedelta(days=days))]
    return float(part.mean()) if len(part) == days else None


def baseline_of(features, period):
    """비교용 단순 예측: 주 단위는 '지난 7일 평균', 월 단위는 '최근 28일 평균'을 그대로 쓰는 방법"""
    return float(features[0] if period == "week" else features[1])


def season_factors(series):
    """
    '분기 안에서 몇 번째 달이냐'에 따른 매출 크기 비율을 구합니다. (평균 = 1.0)
    시연용 시뮬레이터가 과거 데이터와 비슷한 흐름의 가상 매출을 만들 때 사용합니다.
    (2017년 데이터는 분기 마지막 달에 매출이 크고, 첫 달에 작은 패턴이 있습니다.)
    """
    factors = {1: 1.0, 2: 1.0, 3: 1.0}
    if len(series) < 60:
        return factors
    overall = series.mean()
    if overall <= 0:
        return factors
    months = [month_in_quarter(d) for d in series.index]
    for miq in (1, 2, 3):
        part = series[[m == miq for m in months]]
        if len(part) >= 10:
            factors[miq] = float(part.mean() / overall)
    return factors
