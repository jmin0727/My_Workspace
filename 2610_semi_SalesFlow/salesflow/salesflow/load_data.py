# load_data.py
# ------------------------------------------------------------
# DB 파일(salesflow.db)을 준비하거나, 처음 상태로 초기화합니다.
#
#   python load_data.py           DB 파일이 없으면 CSV 로 만들고, 있으면 지금 몇 건 들어 있는지만 보여 줌
#   python load_data.py --reset   DB 파일을 지우고 CSV(2017년 데이터)에서 다시 만듦  (시연 전 초기화)
#
# 주의: --reset 은 app.py 를 끈 상태에서 실행하세요. (켜져 있으면 파일이 잠겨 있어 지우지 못할 수 있음)
# ------------------------------------------------------------
import argparse

import db
from config import DB_PATH


def main():
    parser = argparse.ArgumentParser(description="SalesFlow DB 파일 준비 / 초기화")
    parser.add_argument("--reset", action="store_true", help="DB 파일을 지우고 CSV 에서 다시 만듦")
    args = parser.parse_args()

    db.VERBOSE_SEED = True        # 새로 채울 때 적재 결과를 자세히 출력

    if args.reset:
        if not db.delete_db_file():
            print(f"[오류] {DB_PATH.name} 을(를) 지우지 못했습니다. app.py 가 켜져 있다면 Ctrl+C 로 끈 뒤 다시 실행하세요.")
            return
        print(f"[초기화] {DB_PATH.name} 을(를) 지웠습니다. CSV 에서 다시 만듭니다.\n")

    conn = db.get_conn()

    def count(sql):
        return conn.execute(sql).fetchone()[0]

    print("\n[현재 DB 상태]")
    print("  영업 건   :", f"{count('SELECT COUNT(*) FROM deals'):,}")
    print("  변경 이력 :", f"{count('SELECT COUNT(*) FROM deal_history'):,}")
    print("  알림      :", f"{count('SELECT COUNT(*) FROM alerts'):,}")
    print("  가상 오늘 :", db.get_today(conn))
    print(f"\n완료! DB 파일: {DB_PATH}")
    print("다음 순서: (모델이 없으면) python train_model.py / python train_forecast.py  ->  python app.py")


if __name__ == "__main__":
    main()
