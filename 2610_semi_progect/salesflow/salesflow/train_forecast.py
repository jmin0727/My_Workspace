# train_forecast.py
# ------------------------------------------------------------
# '매출 예측 모델'을 주 단위, 월 단위 두 가지로 학습해서 model/ 폴더에 저장합니다. (train_model.py 다음에 한 번 실행)
#
# 예측하는 것
#   주 단위: "기준일까지의 매출을 보고, 다음 7일(월~일)의 '하루 평균 매출'을 맞힌다"
#   월 단위: "기준일까지의 매출을 보고, 다음 30일(다음 달)의 '하루 평균 매출'을 맞힌다"
#   (처음에는 하루 매출을 예측했지만 변동이 너무 커서(문제 기록 D-15) 기간 평균으로 바꿨습니다. D-21, D-26)
#
# 하는 일 (주/월 각각)
#   1) DB 의 Won 건으로 '하루 단위 매출'을 만듭니다.  (2017-03-01 ~ 2017-12-31)
#   2) 날마다 "그날까지의 매출로 다음 기간의 평균을 맞혀 보는" 문제를 만들어 모델 후보 3가지를 비교합니다.
#        - Ridge (선형 회귀)
#        - GradientBoosting (작은 나무 여러 개)
#        - GradientBoosting 개선안 = 타깃 로그변환 + 파생 피처 '지난 분기 같은 시기 평균' (D-33)
#          (수업 lec05/lec11: 회귀에서 y 를 log1p 로 변환해 학습 -> 예측값은 expm1 로 원래 단위로 되돌림)
#      비교 방법: 마지막 91일을 '시험'으로 쓰고, 그 시점에 이미 정답을 알고 있던 데이터로만 학습합니다.
#      (워크 포워드: 실제로 쓸 때와 같은 상황 - 과거만 보고 미래를 맞힘)
#   3) 오차(MAE)가 더 작은 모델을 골라 전체 데이터로 다시 학습하고 저장합니다.
#
# 4) 화면용 '검증 결과'를 만듭니다. (2017년 마지막 3개월 = 실제 데이터)
#      주 단위: 10~12월의 13주, 월 단위: 10·11·12월
#      각 기간마다 '그 기간 직전까지 정답을 알 수 있었던 데이터'로만 학습한 모델로 예측 -> 실제값과 비교
#      (2018년 이후 시뮬레이터가 만든 가상 매출은 예측에 쓰지 않습니다. 문제 기록 D-32)
#
# 실행:  python train_forecast.py
# ------------------------------------------------------------
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import GradientBoostingRegressor
from sklearn.linear_model import Ridge

from config import FORECAST_MODEL_PATH, MODEL_DIR
from db import get_conn
from ml_features import (FORECAST_FEATURES, EXTRA_FEATURES, PERIODS, HORIZON_DAYS, daily_revenue,
                         forecast_features, forecast_target, baseline_of, period_bounds, add_days)

TEST_DAYS = 91        # 마지막 91일(13주)로 모델 점수를 매김
REFIT_EVERY = 7       # 시험 중에는 7일마다 모델을 다시 학습
PERIOD_NAMES = {"week": "주 단위 (다음 7일)", "month": "월 단위 (다음 30일)"}
BASELINE_NAMES = {"week": "지난 7일 평균 그대로", "month": "최근 28일 평균 그대로"}


def make_candidates():
    """
    비교할 모델 후보. 이름 -> {make: 모델을 새로 만드는 함수, extra: 파생 피처 사용, log: 타깃 로그변환}
    분석 근거(시험 구간을 바꿔 가며 비교, D-33):
      - 주 단위: 개선안이 시험 구간 4가지 모두에서 더 정확 (평균 오차 12.2% -> 11.0%)
      - 월 단위: Ridge 가 여전히 가장 정확 -> 자동 선택에 맡김
      - GridSearchCV 튜닝, RandomForest, 피처 더 추가(14일/91일 평균, 수주 건수)는 오히려 나빠져서 제외 (과적합)
    """
    gb = lambda: GradientBoostingRegressor(n_estimators=150, max_depth=2, learning_rate=0.05, random_state=0)
    return {
        "Ridge":                   {"make": lambda: Ridge(alpha=1.0), "extra": False, "log": False},
        "GradientBoosting":        {"make": gb,                       "extra": False, "log": False},
        "GradientBoosting(개선)":  {"make": gb,                       "extra": True,  "log": True},
    }


def fit_model(cand, X, y):
    """후보 하나를 학습. log=True 이면 정답을 log1p 로 바꿔 학습 (큰 값의 영향이 줄어듦)"""
    model = cand["make"]()
    model.fit(X, np.log1p(y) if cand["log"] else y)
    return model


def predict_one(cand, model, x):
    """예측 한 개. 로그로 학습했으면 expm1 로 원래 단위($)로 되돌림"""
    p = float(model.predict([x])[0])
    return float(np.expm1(p)) if cand["log"] else p


def make_dataset(series, origins, period, extra=False):
    """각 기준일에 대해 (입력값, 다음 기간 하루 평균) 을 만듭니다. 정답이 없는 기준일은 건너뜀"""
    X, y = [], []
    for origin in origins:
        row = forecast_features(series, origin, period, extra)
        target = forecast_target(series, origin, period)
        if row is not None and target is not None:
            X.append(row)
            y.append(target)
    return np.array(X, dtype=float), np.array(y, dtype=float)


def walk_forward(series, cand, test_origins, period):
    """시험 기간의 기준일마다 '그 시점에 정답을 알 수 있었던 데이터로만 학습한 모델'로 예측합니다."""
    predictions = []
    model = None
    for i, origin in enumerate(test_origins):
        if model is None or i % REFIT_EVERY == 0:
            # 정답(다음 기간)이 origin 까지 모두 끝난 기준일만 학습에 사용 -> 미래 정보 차단
            known = series.index[series.index <= origin - pd.Timedelta(days=HORIZON_DAYS[period])]
            X, y = make_dataset(series, known, period, cand["extra"])
            model = fit_model(cand, X, y)
        predictions.append(predict_one(cand, model, forecast_features(series, origin, period, cand["extra"])))
    return np.array(predictions)


def backtest(series, model_name, period, residual_low, residual_high):
    """
    화면에 보여줄 검증 결과: 시험 구간(마지막 TEST_DAYS 일)에 시작하는 주(월~일) 또는 달마다
    직전 날까지의 데이터로 예측하고 실제 하루 평균과 비교합니다.
    """
    test_from = series.index[-TEST_DAYS]
    last_day = f"{series.index[-1]:%Y-%m-%d}"
    start, end = period_bounds(f"{test_from:%Y-%m-%d}", period)   # 시험 구간 첫날이 속한 주/달부터 (10-02 -> 주: 10-02, 월: 10-01)

    rows = []
    while end <= last_day:
        origin = pd.Timestamp(add_days(start, -1))           # 예측하는 날 = 기간 시작 전날 (주: 일요일, 월: 말일)
        # 정답(다음 기간)이 origin 까지 모두 끝난 기준일만 학습에 사용 -> 미래 정보 차단
        known = series.index[series.index <= origin - pd.Timedelta(days=HORIZON_DAYS[period])]
        cand = make_candidates()[model_name]
        X, y = make_dataset(series, known, period, cand["extra"])
        model = fit_model(cand, X, y)
        x = forecast_features(series, origin, period, cand["extra"])
        predicted = max(predict_one(cand, model, x), 0.0)
        part = series[(series.index >= pd.Timestamp(start)) & (series.index <= pd.Timestamp(end))]
        rows.append({
            "start": start, "end": end,
            "predicted": predicted,
            "baseline": baseline_of(x, period),
            "actual": float(part.mean()),
            "low": max(predicted + residual_low, 0.0),
            "high": predicted + residual_high,
        })
        start, end = period_bounds(add_days(end, 1), period)
    return rows


def train_one(series, period):
    """주 또는 월 하나에 대해 모델을 비교/선택하고, 저장할 정보를 돌려줍니다."""
    horizon = HORIZON_DAYS[period]
    candidates = series.index[-(TEST_DAYS + horizon):-horizon]
    test_origins = [d for d in candidates if forecast_target(series, d, period) is not None]
    actual = np.array([forecast_target(series, d, period) for d in test_origins])

    baseline = np.array([baseline_of(forecast_features(series, d, period), period) for d in test_origins])
    baseline_mae = float(np.abs(baseline - actual).mean())

    print(f"\n[{PERIOD_NAMES[period]}] 시험 기준일 {len(test_origins)}개 ({test_origins[0]:%Y-%m-%d} ~ {test_origins[-1]:%Y-%m-%d})")
    print(f"  {BASELINE_NAMES[period]:<22} 평균 오차 ${baseline_mae:>7,.0f}  ({baseline_mae / actual.mean() * 100:.0f}%)")

    results = {}
    for name, cand in make_candidates().items():
        pred = walk_forward(series, cand, test_origins, period)
        mae = float(np.abs(pred - actual).mean())
        results[name] = (mae, pred)
        print(f"  {name:<22} 평균 오차 ${mae:>7,.0f}  ({mae / actual.mean() * 100:.0f}%)  기준 대비 {(1 - mae / baseline_mae) * 100:+.1f}%")

    best_name = min(results, key=lambda k: results[k][0])
    best_mae, best_pred = results[best_name]

    # 예상 범위: 시험 기간의 오차(실제 - 예측) 중 하위 10%, 상위 10% 지점
    residual = actual - best_pred

    # 선택한 모델을 전체 데이터로 다시 학습
    cand = make_candidates()[best_name]
    X, y = make_dataset(series, series.index, period, cand["extra"])
    model = fit_model(cand, X, y)
    print(f"  -> 선택: {best_name} (예상 범위: 예측값 {np.percentile(residual, 10):+,.0f} ~ {np.percentile(residual, 90):+,.0f})")
    features = FORECAST_FEATURES + (EXTRA_FEATURES if cand["extra"] else [])
    if hasattr(model, "feature_importances_"):            # 트리 모델: 피처 중요도 (수업 lec11)
        print("  피처 중요도: " + ", ".join(f"{n} {v:.2f}" for n, v in zip(features, model.feature_importances_)))

    rows = backtest(series, best_name, period, float(np.percentile(residual, 10)), float(np.percentile(residual, 90)))
    model_mae = np.mean([abs(r["predicted"] - r["actual"]) for r in rows])
    base_mae = np.mean([abs(r["baseline"] - r["actual"]) for r in rows])
    print(f"  [화면용 검증] {rows[0]['start']} ~ {rows[-1]['end']} {len(rows)}개 기간: "
          f"모델 오차 ${model_mae:,.0f} / 단순 예측 ${base_mae:,.0f}")

    return {
        "model": model,
        "kind": best_name,
        "backtest": rows,
        "features": features,
        "log_target": cand["log"],
        "residual_low": float(np.percentile(residual, 10)),
        "residual_high": float(np.percentile(residual, 90)),
        "mae": best_mae,
        "baseline_mae": baseline_mae,
        "test_mean": float(actual.mean()),
    }


def main():
    conn = get_conn()
    series = daily_revenue(conn)
    conn.close()
    if len(series) < 28 + TEST_DAYS + 90:
        print("매출 데이터가 부족합니다. 먼저 python load_data.py 를 실행하세요.")
        return

    print(f"[데이터] 하루 매출 {len(series)}일 ({series.index[0]:%Y-%m-%d} ~ {series.index[-1]:%Y-%m-%d}), 하루 평균 ${series.mean():,.0f}")
    saved = {"version": 3, "trained_until": f"{series.index[-1]:%Y-%m-%d}"}     # version: app.py 가 예전 파일인지 구분 (3 = 검증 결과 포함)
    for period in PERIODS:
        saved[period] = train_one(series, period)

    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump(saved, FORECAST_MODEL_PATH)
    print(f"\n저장 위치: {FORECAST_MODEL_PATH}")
    print("다음 순서: python app.py")


if __name__ == "__main__":
    main()
