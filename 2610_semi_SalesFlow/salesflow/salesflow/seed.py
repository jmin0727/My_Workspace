# seed.py
# ------------------------------------------------------------
# data/ 폴더의 CSV 5개를 읽어서 전처리한 뒤 DB 파일(salesflow.db)에 채워 넣습니다.
#
# 호출하는 곳: db.get_conn() 이 처음 불릴 때, DB 에 영업 건이 하나도 없으면 한 번
#             (= DB 파일을 처음 만들 때, 또는 --reset 으로 지운 뒤)
# ------------------------------------------------------------
import pandas as pd

from config import DATA_DIR
from utils import now_str


def seed_database(conn, verbose=False):
    """CSV -> 전처리 -> 이미 만들어 둔 테이블에 행 추가. 넣은 건수 요약(dict)을 돌려줍니다."""
    # 1) CSV 읽기
    products = pd.read_csv(DATA_DIR / "products.csv")
    costs = pd.read_csv(DATA_DIR / "product_costs.csv")      # 상품별 가상 원가 (시연용)
    accounts = pd.read_csv(DATA_DIR / "accounts.csv")
    agents = pd.read_csv(DATA_DIR / "sales_teams.csv")       # 테이블 이름은 sales_agents
    deals = pd.read_csv(DATA_DIR / "sales_pipeline.csv")

    # 2) 전처리 : 원본 데이터의 표기 오류 고치기 (문제 기록 D-01, D-04, D-08)
    gtx_count = int((deals["product"] == "GTXPro").sum())
    deals["product"] = deals["product"].replace("GTXPro", "GTX Pro")
    accounts["sector"] = accounts["sector"].replace("technolgy", "technology")
    accounts["office_location"] = accounts["office_location"].replace("Philipines", "Philippines")

    # 2-1) 상품에 가상 원가와 마진(정가 - 원가) 붙이기
    products = products.merge(costs, on="product", how="left")
    no_cost = products[products["cost"].isna()]["product"].tolist()
    products["margin"] = products["sales_price"] - products["cost"]

    # 3) 영업 건에 생성/수정 시각 컬럼 추가
    now = now_str()
    deals["created_at"] = now
    deals["updated_at"] = now

    # 4) DB 에 저장
    products.to_sql("products", conn, if_exists="append", index=False)
    accounts.to_sql("accounts", conn, if_exists="append", index=False)
    agents.to_sql("sales_agents", conn, if_exists="append", index=False)
    deals.to_sql("deals", conn, if_exists="append", index=False)
    conn.commit()

    # 5) 점검: 상품/담당자/고객사가 마스터에 없는 값이 있는지 (0이어야 정상)
    def count(sql):
        return conn.execute(sql).fetchone()[0]

    summary = {
        "products": count("SELECT COUNT(*) FROM products"),
        "accounts": count("SELECT COUNT(*) FROM accounts"),
        "sales_agents": count("SELECT COUNT(*) FROM sales_agents"),
        "deals": count("SELECT COUNT(*) FROM deals"),
        "won": count("SELECT COUNT(*) FROM deals WHERE deal_stage='Won'"),
        "won_revenue": count("SELECT SUM(close_value) FROM deals WHERE deal_stage='Won'"),
        "bad_product": count("SELECT COUNT(*) FROM deals WHERE product NOT IN (SELECT product FROM products)"),
        "bad_agent": count("SELECT COUNT(*) FROM deals WHERE sales_agent NOT IN (SELECT sales_agent FROM sales_agents)"),
        "bad_account": count("SELECT COUNT(*) FROM deals WHERE account IS NOT NULL AND account NOT IN (SELECT account FROM accounts)"),
        "gtx_fixed": gtx_count,
        "no_cost": no_cost,
    }

    if verbose:
        print(f"[전처리] 상품명 GTXPro -> GTX Pro : {gtx_count}건 수정")
        if no_cost:
            print("[주의] 원가가 없는 상품:", no_cost, "-> data/product_costs.csv 에 추가하세요. (마진 계산에서 빠짐)")
        print("[원가] 상품별 정가 / 가상 원가 / 마진율(정가 기준)")
        for _, p in products.iterrows():
            if pd.notna(p["cost"]):
                print(f"   {p['product']:<15} ${p['sales_price']:>7,} / ${p['cost']:>7,.0f} / {p['margin'] / p['sales_price'] * 100:4.1f}%")
        print("\n[적재 결과]")
        print("  products     :", summary["products"])
        print("  accounts     :", summary["accounts"])
        print("  sales_agents :", summary["sales_agents"])
        print("  deals        :", summary["deals"])
        print("  Won 건수     :", summary["won"])
        print("  Won 매출 합계:", f"{summary['won_revenue']:,.0f}")
        print("\n[점검] 마스터에 없는 값 -> 상품:", summary["bad_product"], "/ 담당자:", summary["bad_agent"],
              "/ 고객사:", summary["bad_account"])
        if summary["bad_product"] or summary["bad_agent"] or summary["bad_account"]:
            print("  ※ 0이 아니면 CSV 값을 확인하세요. (문제 기록에 남겨 두세요)")
    return summary
