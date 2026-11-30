# config.py
# ------------------------------------------------------------
# 프로젝트 전체에서 쓰는 설정값을 한 곳에 모아 둔 파일입니다.
# 토픽 이름이나 서버 주소를 바꿀 때는 여기만 고치면 됩니다.
# (문제 기록 P-06: 파일마다 토픽 이름이 달라서 생기는 문제를 막기 위해)
# ------------------------------------------------------------
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent                    # 이 파일이 있는 폴더
DATA_DIR = BASE_DIR / "data"                                  # CSV 파일 폴더
DB_PATH = BASE_DIR / "salesflow.db"                           # SQLite DB 파일 (없으면 처음 실행 때 CSV 로 만들어짐)
MODEL_DIR = BASE_DIR / "model"                                # 학습한 모델을 저장하는 폴더
ANOMALY_MODEL_PATH = MODEL_DIR / "anomaly_model.joblib"       # 계약 이상 탐지 모델 (train_model.py)
FORECAST_MODEL_PATH = MODEL_DIR / "forecast_model.joblib"     # 주/월 매출 예측 모델 + 2017년 검증 결과 (train_forecast.py)

# ---- Kafka ----
KAFKA_SERVER = "localhost:9092"
KAFKA_TOPIC = "deal-events"           # 영업 건 등록/수정 이벤트가 흐르는 토픽
KAFKA_GROUP = "salesflow-consumer"    # consumer 그룹 이름 (실행할 때마다 뒤에 무작위 글자를 붙여 새 그룹으로 시작)

# ---- 영업 단계 (진행 순서대로) ----
STAGES = ["Prospecting", "Engaging", "Won", "Lost"]

# ---- 영업 건(deals)에서 등록/수정할 수 있는 항목 ----
DEAL_FIELDS = [
    "sales_agent",   # 영업 담당자
    "product",       # 상품
    "account",       # 고객사 (아직 모르면 비어 있을 수 있음)
    "deal_stage",    # 영업 단계
    "engage_date",   # 영업 시작일
    "close_date",    # 계약(종료)일
    "close_value",   # 계약 금액
]

# ---- 웹 ----
WEB_PORT = 5555
PAGE_SIZE = 15            # 영업 목록에서 한 페이지에 보여줄 건수
HISTORY_PAGE_SIZE = 20    # 변경 이력 페이지에서 한 페이지에 보여줄 건수

# ---- 시뮬레이터 (producer_sim.py) ----
# 시연용 '가상 시간': 실제 30초 = 가상의 하루  (영업 이벤트가 약 0.5초마다 하나씩 들어옴)
# 예측에 쓰지 않으므로(D-32) 화면에서 변화를 따라가기 편한 속도로 정했습니다. 바꾸려면 아래 숫자만 고치거나
# python app.py --sim --seconds-per-day 10 처럼 실행하세요.
SIM_SECONDS_PER_DAY = 30  # 가상의 하루가 실제로 몇 초인지
SIM_EVENTS_PER_DAY = 61   # 가상의 하루 동안 보내는 이벤트 수 (평균)
                          # 61개 -> 하루에 Won 이 약 14건 -> 2017년 실제 데이터의 하루 평균(13.8건)과 비슷
SIM_ABNORMAL_RATE = 0.05  # 계약 결과 이벤트 중 일부러 이상한 금액으로 만들 확률 (이상 탐지 시연용)
