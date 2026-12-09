# db.py
# ------------------------------------------------------------
# 'SQLite 파일 DB'(salesflow.db) 연결과 테이블 정의를 모아 둔 파일입니다.
#
# 이 버전은 데이터를 파일(salesflow.db)에 저장합니다.
#   - DB 파일이 없으면(처음 실행) 테이블을 만들고 data/ 폴더의 CSV 를 채웁니다. (seed.py)
#   - DB 파일이 이미 있으면 CSV 를 다시 읽지 않고 그대로 이어서 씁니다.
#   - 프로그램을 꺼도 데이터(새로 등록한 영업 건, 변경 이력, 알림)가 남습니다.
#   - 처음 상태로 되돌리려면:  python load_data.py --reset   또는   python app.py --reset
#   - 웹 서버, consumer, 시뮬레이터는 지금처럼 한 프로그램(app.py) 안에서 연결 하나를 함께 씁니다.
#
# 테이블 구성
#   products          상품 목록 (정가, 가상 원가, 정가 기준 마진 포함)
#   accounts          고객사 목록
#   sales_agents      영업 담당자 목록 (매니저, 지역)
#   deals             영업 건 (sales_pipeline.csv 가 들어가는 핵심 테이블)
#   deal_history      영업 건이 등록/수정될 때마다 남기는 변경 이력
#   alerts            계약 이상 탐지, 계약 실패 같은 알림 (is_read: 확인 여부)
#   processed_events  이미 처리한 Kafka 이벤트 번호 (같은 이벤트를 두 번 처리하지 않기 위함)
# ------------------------------------------------------------
import sqlite3
import threading

from config import DB_PATH

SCHEMA = """
-- cost(원가)는 원본 데이터에 없어서 data/product_costs.csv 에 정한 '시연용 가상 값'입니다.
-- margin = sales_price - cost  (정가에 팔았을 때 남는 금액)
CREATE TABLE IF NOT EXISTS products (
    product      TEXT PRIMARY KEY,
    series       TEXT,
    sales_price  INTEGER,
    cost         INTEGER,
    margin       INTEGER
);

CREATE TABLE IF NOT EXISTS accounts (
    account           TEXT PRIMARY KEY,
    sector            TEXT,
    year_established  INTEGER,
    revenue           REAL,
    employees         INTEGER,
    office_location   TEXT,
    subsidiary_of     TEXT
);

CREATE TABLE IF NOT EXISTS sales_agents (
    sales_agent      TEXT PRIMARY KEY,
    manager          TEXT,
    regional_office  TEXT
);

-- 고객사(account)가 비어 있는 건이 있으므로 NULL을 허용합니다. (문제 기록 D-02)
CREATE TABLE IF NOT EXISTS deals (
    opportunity_id  TEXT PRIMARY KEY,
    sales_agent     TEXT,
    product         TEXT,
    account         TEXT,
    deal_stage      TEXT NOT NULL,
    engage_date     TEXT,
    close_date      TEXT,
    close_value     REAL,
    created_at      TEXT,
    updated_at      TEXT
);

CREATE TABLE IF NOT EXISTS deal_history (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    opportunity_id  TEXT,
    change_type     TEXT,      -- CREATE(신규 등록) / UPDATE(수정)
    field_name      TEXT,      -- 바뀐 항목 이름
    old_value       TEXT,      -- 바뀌기 전 값
    new_value       TEXT,      -- 바뀐 후 값
    changed_at      TEXT
);

CREATE TABLE IF NOT EXISTS alerts (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    opportunity_id  TEXT,
    alert_type      TEXT,      -- ANOMALY(계약 이상) / LOST(계약 실패)
    message         TEXT,
    created_at      TEXT,
    is_read         INTEGER NOT NULL DEFAULT 0,    -- 0 = 아직 안 읽음, 1 = 확인함
    read_at         TEXT
);

CREATE TABLE IF NOT EXISTS processed_events (
    event_id      TEXT PRIMARY KEY,
    processed_at  TEXT
);

CREATE INDEX IF NOT EXISTS idx_deals_stage       ON deals(deal_stage);
CREATE INDEX IF NOT EXISTS idx_deals_close_date  ON deals(close_date);
CREATE INDEX IF NOT EXISTS idx_deals_engage_date ON deals(engage_date);
CREATE INDEX IF NOT EXISTS idx_history_opp       ON deal_history(opportunity_id);
CREATE INDEX IF NOT EXISTS idx_alerts_read       ON alerts(is_read);
"""


# ---- 연결 하나를 여러 스레드(웹 요청, consumer, 시뮬레이터)가 함께 씁니다. ----
# 여러 스레드가 동시에 같은 연결을 쓰면 꼬일 수 있어서, 아래 락(자물쇠)으로 한 번에 하나씩만 실행합니다.
# (메모리 DB 때 만든 구조를 그대로 써서, 다른 파일의 DB 코드는 고치지 않아도 됩니다.)
_lock = threading.RLock()          # RLock: 같은 스레드가 다시 잠가도 괜찮은 자물쇠
_init_lock = threading.Lock()
_shared = None                     # 프로세스 안에서 딱 하나만 만드는 DB 연결
VERBOSE_SEED = False               # True 면 CSV 적재 결과를 자세히 출력 (load_data.py 가 켬)


class QueryResult:
    """execute() 결과. 락 안에서 결과를 전부 꺼내 두므로, 락 밖에서 읽어도 다른 스레드와 꼬이지 않습니다."""

    def __init__(self, rows, rowcount, lastrowid):
        self.rows = rows
        self.rowcount = rowcount
        self.lastrowid = lastrowid
        self._pos = 0

    def fetchall(self):
        rest, self._pos = self.rows[self._pos:], len(self.rows)
        return rest

    def fetchone(self):
        if self._pos >= len(self.rows):
            return None
        self._pos += 1
        return self.rows[self._pos - 1]

    def __iter__(self):
        return iter(self.fetchall())


class SharedConnection(sqlite3.Connection):
    """sqlite3 연결 + 락. 다른 코드는 예전과 똑같이 conn.execute(...), with conn:, conn.close() 를 쓰면 됩니다."""

    def execute(self, sql, params=()):
        with _lock:
            cur = super().execute(sql, params)
            return QueryResult(cur.fetchall(), cur.rowcount, cur.lastrowid)

    def executescript(self, script):
        with _lock:
            return super().executescript(script)

    def commit(self):
        with _lock:
            return super().commit()

    def __enter__(self):               # with conn:  블록 전체를 락으로 감쌈 (끝나면 commit, 오류면 rollback)
        _lock.acquire()
        try:
            return super().__enter__()
        except BaseException:
            _lock.release()
            raise

    def __exit__(self, *exc_info):
        try:
            return super().__exit__(*exc_info)
        finally:
            _lock.release()

    def close(self):                   # 연결은 모두가 함께 쓰므로, 각 코드가 close() 해도 닫지 않습니다.
        pass


def get_conn():
    """
    DB 파일 연결을 돌려줍니다. 처음 부를 때 한 번만 연결합니다. (이후에는 같은 연결을 돌려줌)
      - DB 파일이 없거나 비어 있으면: 테이블을 만들고 CSV 를 채움
      - DB 파일에 이미 데이터가 있으면: 그대로 사용 (CSV 를 다시 읽지 않음)
      - Row 설정: 결과를 row["컬럼명"] 처럼 이름으로 읽을 수 있음
    """
    global _shared
    if _shared is None:
        with _init_lock:
            if _shared is None:
                from seed import seed_database           # 순환 import 를 피하려고 함수 안에서 불러옴
                # timeout=10 : 다른 프로그램(예: train_model.py)이 파일을 쓰는 중이면 최대 10초 기다림
                conn = sqlite3.connect(DB_PATH, factory=SharedConnection, check_same_thread=False, timeout=10)
                conn.row_factory = sqlite3.Row
                # WAL 모드: 한쪽이 쓰는 동안에도 다른 프로그램이 읽을 수 있게 해 주는 SQLite 설정
                conn.execute("PRAGMA journal_mode=WAL")
                conn.executescript(SCHEMA)               # IF NOT EXISTS 라서 이미 있으면 그대로 둠
                deal_count = conn.execute("SELECT COUNT(*) FROM deals").fetchone()[0]
                if deal_count == 0:
                    summary = seed_database(conn, verbose=VERBOSE_SEED)
                    print(f"[DB] 새 DB 파일을 만들고 CSV 에서 영업 건 {summary['deals']:,}건을 불러왔습니다. ({DB_PATH.name})")
                else:
                    print(f"[DB] 기존 DB 파일을 사용합니다. 영업 건 {deal_count:,}건 ({DB_PATH.name})")
                _shared = conn
    return _shared


def close_db():
    """열려 있는 DB 연결을 실제로 닫습니다. (각 코드의 conn.close() 는 아무 일도 안 하므로, 초기화 전에 이걸 부름)"""
    global _shared
    with _init_lock:
        if _shared is not None:
            sqlite3.Connection.close(_shared)
            _shared = None


def delete_db_file():
    """
    DB 파일을 지웁니다. 다음 get_conn() 때 CSV 에서 새로 만들어집니다. (초기화용)
    WAL 모드는 salesflow.db 옆에 -wal, -shm 파일을 같이 만들기 때문에 셋 다 지웁니다.
    반환값: 지웠으면 True, 다른 프로그램이 쓰고 있어서 못 지웠으면 False
    """
    close_db()
    for path in (DB_PATH, DB_PATH.with_name(DB_PATH.name + "-wal"), DB_PATH.with_name(DB_PATH.name + "-shm")):
        try:
            path.unlink(missing_ok=True)
        except PermissionError:          # Windows: app.py 가 켜져 있으면 파일이 잠겨 있음
            return False
    return True


def reset_db():
    """DB 를 처음 상태(CSV)로 되돌립니다. (테스트/초기화용)  파일을 지운 뒤 다시 만들고 채웁니다."""
    if not delete_db_file():
        return False
    get_conn()
    return True


def create_tables(conn):
    conn.executescript(SCHEMA)


def get_today(conn):
    """
    이 프로젝트의 '오늘' 날짜를 돌려줍니다.
    데이터가 2017년 것이라 컴퓨터의 실제 오늘 날짜를 쓰면 맞지 않습니다.
    그래서 DB에 들어 있는 가장 최근 날짜(시작일/종료일 중 큰 값)를 '오늘'로 봅니다.
    """
    latest_close = conn.execute("SELECT MAX(close_date) FROM deals").fetchone()[0]
    latest_engage = conn.execute("SELECT MAX(engage_date) FROM deals").fetchone()[0]
    dates = [d for d in (latest_close, latest_engage) if d]
    return max(dates) if dates else "2017-12-31"
