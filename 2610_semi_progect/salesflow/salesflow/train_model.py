# train_model.py
# ------------------------------------------------------------
# '계약 이상 탐지 모델'을 학습해서 model/ 폴더에 저장합니다. (load_data.py 다음에 한 번 실행)
#
# 이 파일이 만드는 두 가지 기준
#
# 1) 계약 이상 탐지 (IsolationForest)
#    성사(Won)된 계약 하나를 두 가지 숫자로 봅니다.
#      - 정가 대비 비율 = 계약 금액 ÷ 정가   (보통 0.75 ~ 1.25)
#      - 영업 기간(일)  = 계약일 - 영업 시작일 (보통 1 ~ 120일)
#    평소 계약과 많이 다른 계약(너무 싸게/비싸게, 너무 오래 걸린)을 이상으로 알려줍니다.
#    + 안전장치: 학습 데이터에서 한 번도 못 본 범위로 벗어나면 모델이 놓쳐도 이상으로 처리합니다.
#
#    왜 특성이 2개뿐인가? (문제 기록 D-14)
#      정가, 고객사 규모 같은 특성을 더 넣어 봤더니 오히려 이상값을 못 잡았습니다.
#      이 데이터에서는 그 값들이 금액/기간과 관계가 없어서 '잡음'만 늘리기 때문입니다.
#      (직접 확인해 보려면 python eval_anomaly.py)
#
# 2) 장기 미진행 기준
#    성사된 건들이 '시작일 -> 계약일'까지 걸린 날짜의 95%가 끝나는 날수(예: 116일)보다
#    오래 Engaging 상태인 건을 장기 미진행으로 봅니다.
#
# ※ Won/Lost(성사 여부) 예측은 시도했지만 성능이 나오지 않아 제외했습니다. (문제 기록 D-05)
#
# 실행:  python train_model.py
# ------------------------------------------------------------
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest

from config import ANOMALY_MODEL_PATH, MODEL_DIR
from db import get_conn
from ml_features import ANOMALY_FEATURES, check_deal_anomaly

CONTAMINATION = 0.01     # 학습 데이터 중 약 1%를 '이상'으로 볼지 (값을 키우면 더 많이 잡음)
STALL_PERCENTILE = 95    # 성사 건의 몇 %가 끝나는 날수를 '장기 미진행' 기준으로 쓸지
GUARD_MARGIN = 0.10      # 안전장치: 학습 데이터 범위(최소~최대)의 10%만큼 더 벗어나면 이상


def load_won_deals():
    """학습 데이터: 성사(Won)된 영업 건 + 상품 정가"""
    conn = get_conn()
    won = pd.read_sql_query("""
        SELECT d.close_value, d.engage_date, d.close_date, p.sales_price
        FROM deals d
        JOIN products p ON d.product = p.product
        WHERE d.deal_stage = 'Won' AND d.close_value IS NOT NULL
          AND d.engage_date IS NOT NULL AND d.close_date IS NOT NULL
    """, conn)
    conn.close()
    won["ratio"] = won["close_value"] / won["sales_price"]
    won["days"] = (pd.to_datetime(won["close_date"]) - pd.to_datetime(won["engage_date"])).dt.days
    return won


def main():
    won = load_won_deals()
    if len(won) < 100:
        print("Won 데이터가 부족합니다. 먼저 python load_data.py 를 실행하세요.")
        return

    # 1) 이상 탐지 모델 학습
    X = won[ANOMALY_FEATURES].values
    model = IsolationForest(n_estimators=200, contamination=CONTAMINATION, random_state=42)
    model.fit(X)

    # 안전장치 범위: 학습 데이터의 최소~최대에서 10% 더 넓힌 범위
    low, high = X.min(axis=0), X.max(axis=0)
    span = high - low
    guard_low, guard_high = low - GUARD_MARGIN * span, high + GUARD_MARGIN * span

    # 이유 설명에 쓰는 '평소 범위' (1% ~ 99%)
    typical_low = np.percentile(X, 1, axis=0)
    typical_high = np.percentile(X, 99, axis=0)

    # 2) 장기 미진행 기준 날수
    stall_days = int(np.ceil(np.percentile(won["days"], STALL_PERCENTILE)))

    info = {
        "model": model,
        "features": ANOMALY_FEATURES,
        "guard_low": guard_low, "guard_high": guard_high,
        "typical_low": typical_low, "typical_high": typical_high,
        "stall_days": stall_days,
    }

    # 3) 저장
    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump(info, ANOMALY_MODEL_PATH)

    # 4) 결과 확인
    flagged = sum(check_deal_anomaly(info, r, d)[0] for r, d in X)
    print(f"[학습 완료] Won {len(won):,}건으로 학습")
    print(f"  평소 범위(1~99%): 정가 대비 {typical_low[0] * 100:.0f}~{typical_high[0] * 100:.0f}% / 영업 기간 {typical_low[1]:.0f}~{typical_high[1]:.0f}일")
    print(f"  학습 데이터 중 이상으로 분류된 건수: {flagged}건 ({flagged / len(won) * 100:.1f}%)")
    print("  직접 확인:")
    for r, d in [(1.0, 50), (0.5, 50), (2.0, 50), (1.0, 300), (1.4, 160)]:
        is_bad, reasons = check_deal_anomaly(info, r, d)
        print(f"    정가의 {r * 100:.0f}%, {d}일 -> {'이상: ' + ' / '.join(reasons) if is_bad else '정상'}")
    print(f"  장기 미진행 기준: {stall_days}일 (성사 건의 {STALL_PERCENTILE}%가 이 안에 끝남)")
    print(f"\n저장 위치: {ANOMALY_MODEL_PATH}")
    print("다음 순서: python train_forecast.py")


if __name__ == "__main__":
    main()
