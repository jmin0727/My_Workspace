# eval_anomaly.py
# ------------------------------------------------------------
# 이상 탐지 모델에 '특성(입력값)'을 더 넣으면 정말 좋아지는지 확인해 보는 실험입니다.
# (선택 사항: 프로젝트 실행에는 필요 없고, 발표 자료/문제 기록 D-14 의 근거로 쓰는 파일입니다)
#
# 실험 방법
#   1) Won 계약의 70%로 모델을 학습하고, 나머지 30%로 시험합니다.
#   2) 시험 데이터에 일부러 '이상한 계약'을 만들어 섞습니다. (정답을 아는 이상값)
#        - 금액 이상 : 정가의 35%, 45%, 180%, 250%
#        - 기간 이상 : 영업 기간 200~420일
#        - 둘 다 약간 이상 : 정가의 60% 또는 145% + 기간 120~200일
#   3) 특성 조합마다 '이상값을 몇 %나 잡았는지'와 '정상 계약을 잘못 이상이라고 한 비율'을 비교합니다.
#
# 실행:  python eval_anomaly.py        (load_data.py 를 먼저 실행해야 합니다)
# ------------------------------------------------------------
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from db import get_conn

FEATURE_SETS = {
    "A 비율만 (이전 방식)": ["ratio"],
    "B 비율 + 기간 (모델만)": ["ratio", "days"],
    "C B + 상품 정가": ["ratio", "days", "price_log"],
    "D C + 고객사 규모": ["ratio", "days", "price_log", "account_revenue_log"],
}


def main():
    conn = get_conn()
    won = pd.read_sql_query("""
        SELECT d.close_value, d.engage_date, d.close_date, p.sales_price, a.revenue AS account_revenue
        FROM deals d
        JOIN products p ON d.product = p.product
        LEFT JOIN accounts a ON d.account = a.account
        WHERE d.deal_stage = 'Won' AND d.close_value IS NOT NULL
          AND d.engage_date IS NOT NULL AND d.close_date IS NOT NULL
    """, conn)
    conn.close()

    won["ratio"] = won["close_value"] / won["sales_price"]
    won["days"] = (pd.to_datetime(won["close_date"]) - pd.to_datetime(won["engage_date"])).dt.days
    won["price_log"] = np.log(won["sales_price"])
    won["account_revenue_log"] = np.log(won["account_revenue"].fillna(won["account_revenue"].median()) + 1)

    rng = np.random.default_rng(0)
    order = rng.permutation(len(won))
    cut = int(len(won) * 0.7)
    train, test = won.iloc[order[:cut]], won.iloc[order[cut:]]

    def fake(kind, n=500):
        """시험 데이터에서 n건을 뽑아 일부 값을 이상하게 바꿉니다."""
        rows = test.sample(n, replace=True, random_state=1).copy()
        if kind == "금액 이상":
            rows["ratio"] = rng.choice([0.35, 0.45, 1.8, 2.5], n)
        elif kind == "기간 이상":
            rows["days"] = rng.integers(200, 420, n)
        else:  # 둘 다 약간 이상
            rows["ratio"] = rng.choice([0.6, 1.45], n)
            rows["days"] = rng.integers(120, 200, n)
        return rows

    kinds = ["금액 이상", "기간 이상", "둘 다 약간 이상"]
    result = []
    for name, columns in FEATURE_SETS.items():
        model = IsolationForest(n_estimators=200, contamination=0.01, random_state=42)
        model.fit(train[columns].values)
        line = {"특성 조합": name,
                "정상 오탐%": round((model.predict(test[columns].values) == -1).mean() * 100, 1)}
        for kind in kinds:
            line[kind + " 탐지%"] = round((model.predict(fake(kind)[columns].values) == -1).mean() * 100, 1)
        result.append(line)

    # 최종 방식: B + 안전장치 (학습 데이터의 최솟값~최댓값에서 10% 더 벗어나면 모델이 놓쳐도 이상으로 처리)
    columns = FEATURE_SETS["B 비율 + 기간 (모델만)"]
    model = IsolationForest(n_estimators=200, contamination=0.01, random_state=42).fit(train[columns].values)
    low, high = train[columns].min().values, train[columns].max().values
    margin = 0.10 * (high - low)

    def flagged(frame):
        x = frame[columns].values
        outside = ((x < low - margin) | (x > high + margin)).any(axis=1)
        return (model.predict(x) == -1) | outside

    line = {"특성 조합": "B + 안전장치 (최종)", "정상 오탐%": round(flagged(test).mean() * 100, 1)}
    for kind in kinds:
        line[kind + " 탐지%"] = round(flagged(fake(kind)).mean() * 100, 1)
    result.append(line)

    print(pd.DataFrame(result).to_string(index=False))
    print("\n읽는 법: 탐지%는 높을수록, 정상 오탐%는 낮을수록 좋습니다.")
    print("정가나 고객사 규모처럼 금액/기간과 관계없는 값을 넣으면 모델이 이상값을 오히려 못 잡습니다. (잡음이 늘어서)")
    print("기간(days)은 '기간 이상'을 잡아내는 데 도움이 되지만, 모델만으로는 일부를 놓칩니다.")
    print("그래서 train_model.py 는 B 방식 + '학습 때 못 본 범위를 벗어나면 이상'이라는 안전장치(마지막 줄)를 씁니다.")


if __name__ == "__main__":
    main()
