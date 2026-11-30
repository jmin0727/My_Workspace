# SalesFlow (SQLite 파일 DB 버전) — 실시간 영업 관리 대시보드

영업 건을 등록/수정하면 **Kafka**를 거쳐 DB에 반영되고, 화면이 **Ajax**로 데이터를 불러와 그려지는 미니 프로젝트입니다.
실행 방법(진짜 Kafka + Docker 포함)은 **`RUN_GUIDE.txt`** 에 순서대로 적혀 있습니다.
> **이 버전은 데이터를 DB 파일(`salesflow.db`)에 저장합니다.** 처음 켤 때 파일이 없으면 CSV(2017년 데이터)로 만들고, 껐다 켜도 데이터가 남습니다.
> 처음 상태로 되돌리려면 `python load_data.py --reset` (또는 `python app.py --reset`). 변경 내용은 `PROBLEM_LOG.md` D-34 참고.
> consumer 와 시뮬레이터는 `app.py` 안에서 스레드로 함께 실행됩니다. (DB 연결 하나를 락으로 함께 씀)
> 터미널은 `python app.py` 하나면 됩니다. 화면(메인·영업 목록·변경 이력·알림)은 열 때/검색할 때만 데이터를 불러오며 **자동 새로고침은 없습니다**(새 값은 F5). 상단 종 아이콘과 시뮬레이터 버튼 상태만 3초마다 갱신됩니다. 변경 내용은 `PROBLEM_LOG.md` D-29 참고.

## 1. 전체 흐름

```
[브라우저]  --$.ajax(JSON)-->  [Flask app.py]  --검증 후 전송-->  [Kafka: deal-events]
   ^   (화면에서 저장)                                                   |
   |                                                                   v
   +------ $.ajax 조회 (화면을 열 때) ------ [SQLite DB] <---- [consumer.py: DB 저장 + 변경 이력
                                                          + 알림(계약 실패/이상)]
                                                          ^
                                          [producer_sim.py: 시연용 이벤트 (실제 30초 = 가상 하루)]
```

- 화면에서 저장해도 DB에 바로 쓰지 않습니다. Kafka로 보내고, **consumer.py가 DB에 씁니다.**
  (예외: 알림 '확인' 표시는 화면 상태라 app.py가 직접 DB에 씁니다.)
- 이벤트 종류: `CREATE`(신규), `UPDATE`(수정), `DAY_CLOSE`(가상의 하루 마감 기록)

## 2. 화면 구성 (2026-10-19 개편)

| 화면 | 내용 |
|---|---|
| 상단 바 | 로고 클릭 = 메인, 영업 목록 / 변경 이력, **알림(종) 아이콘**(확인 안 한 알림 수, 최근 5건, 알림 페이지 이동), 새 '계약 이상'은 오른쪽 아래 팝업 |
| 메인 `/` | 1행 누적 매출 · 상품별 마진율 · 평균 마진율 / 2행 계약 성공 · 진행 중 · 전체 영업 건 / 3행 **매출 예측 검증(2017년 실제 데이터, 주/월 선택)** / 4행 월별 계약 매출 추이 · 영업 단계별 현황(원 그래프) / 5행 담당자별 성과 TOP 10 · 상품별 매출 |
| 영업 목록 `/deals` | 상단에 고객사 업종별 · 소재 국가별 · 고객사별 매출 차트, 기간/지역→팀(매니저)→담당자 필터, 금액 정렬, CSV 내려받기, 등록/수정 (CSV 가져오기는 삭제) |
| 변경 이력 `/history` | 변경 없음 (금액에 $ 표시만) |
| 영업 알림 `/alerts` | 확인 안 한 알림 수(종류별), 종류·확인 여부 필터, 하나씩/종류별 모두 확인, 장기 미진행 10건 |

- 금액 단위는 모두 **달러($)** 입니다.
- **원가**는 원본 데이터에 없어서 `data/product_costs.csv` 에 시연용 가상 값을 정했습니다. 마진 = 계약 금액 − 원가, 마진율 = 마진 ÷ 계약 금액.
- **매출 예측 검증**: 2017년 실제 데이터로만 합니다. 10~12월의 각 주(13주)와 각 달(3달)마다 '그 직전까지의 데이터로만 학습한 모델'로 하루 평均 매출을 예측하고 실제와 비교합니다.
  결과: 주 단위 오차 약 12.4% (지난주 평균 그대로 약 26%), 월 단위 약 9% (최근 4주 평균 그대로 약 33%, 3달뿐이라 참고). 화면에 모델 이름은 표시하지 않습니다.
  시뮬레이터가 만드는 2018년 이후 매출은 예측에 쓰지 않습니다. 2017년 패턴을 흉내 낸 가상 값이라 예측 성능의 근거가 될 수 없기 때문입니다. (PROBLEM_LOG D-32)
- 계약 성사 확률 기능은 데이터로 거의 구분할 수 없다는 결론(D-27)에 따라 제거했습니다. (D-32)
- **차트 색**: 모든 차트가 같은 8색 팔레트를 쓰고, 한 차트 안에서는 항목마다 다른 색. Won(수주)=파랑, Lost(미수주)=빨강은 어디서나 같고, 상품 색도 마진율 카드와 상품별 매출 차트에서 같습니다. (`static/charts.js`)
- 원본 데이터에 '팀' 열이 없어서 **팀 = 같은 매니저가 맡은 담당자 묶음**으로 해석했습니다.
- 시뮬레이터가 만드는 2018년 데이터는 **시연용 가상 데이터**입니다.

## 3. 폴더 구조

| 파일 | 역할 |
|---|---|
| `config.py` | 토픽 이름, 주소, 포트, 시뮬레이터 속도 등 **설정 모음** |
| `utils.py` | 현재 시각, 값 변경 비교, Kafka 연결 확인 |
| `db.py` | 테이블 정의, **DB 파일 연결**(스레드가 함께 쓰는 락 포함), 초기화 함수 |
| `seed.py` | CSV → DB 적재 (전처리 + 상품 원가/마진). DB 가 비어 있을 때만 자동 실행 |
| `ml_features.py` | 모델 입력값 계산 (이상 탐지 / 주·월 매출 예측, 학습·사용 공통) |
| `load_data.py` | DB 파일 만들기 / 상태 보기 / `--reset` 으로 초기화 |
| `train_model.py` | 이상 탐지 모델 학습/저장 |
| `train_forecast.py` | 주/월 매출 예측 모델 학습 + 2017년 10~12월 검증 결과 저장 (Ridge / GradientBoosting / GradientBoosting 개선안 중 자동 선택) |
| `analysis/forecast_improve.ipynb` | 매출 예측 성능 개선 분석 노트북 (수업 방법을 하나씩 적용해 비교, D-33) |
| `eval_anomaly.py` | (선택) 이상 탐지 특성 확장 실험 — 발표 근거 |
| `docker-compose.yml` | Kafka(Docker) 설정 |
| `create_topic.py` / `check_kafka.py` | 토픽 생성 / Kafka 연결 점검 |
| `consumer.py` | Kafka 이벤트 → DB 반영, 이력, 알림 (app.py 가 스레드로 실행) |
| `app.py` | Flask 서버 (화면 + API + Kafka 전송 + CSV 내려받기), `--reset` 지원 |
| `producer_sim.py` | 시연용 이벤트 자동 전송 (가상 시간 30초 = 하루). 화면의 [시뮬레이터] 버튼 또는 `--sim` 으로 시작 |
| `templates/` | `base.html`(상단 바, 종 아이콘), `dashboard.html`(메인), `deals.html`, `history.html`, `alerts.html` |
| `static/` | `style.css`, `common.js`(공통 + 종 아이콘), `charts.js`(차트 색과 설정) |
| `data/` | 원본 CSV 5개 + `product_costs.csv`(상품별 가상 원가) |
| `RUN_GUIDE.txt` | 전체 흐름 + 실행 가이드 |
| `PROBLEM_LOG.md` | 문제 및 해결 기록 |

## 4. 빠른 실행 (자세한 설명은 RUN_GUIDE.txt)

```
pip install -r requirements.txt
docker compose up -d            # Kafka 켜기 (healthy 될 때까지 대기)
python check_kafka.py           # 연결 점검
python create_topic.py          # 토픽 만들기

python load_data.py             # 처음 한 번: salesflow.db 만들기 (생략하면 app.py 가 자동으로 만듦)
python train_model.py           # 처음 한 번
python train_forecast.py        # 처음 한 번

python app.py                   # 이것 하나로 웹 + consumer -> http://127.0.0.1:5555
python app.py --sim             # 시뮬레이터도 바로 시작 (실제 30초 = 가상 하루)
python app.py --sim --seconds-per-day 10   # 천천히 (10초 = 하루)
python load_data.py --reset     # 초기화: DB 를 CSV 상태로 (app.py 를 끈 뒤)
```
시뮬레이터는 화면 오른쪽 위 **[시뮬레이터]** 버튼으로 켜고 끌 수 있습니다. 서버를 꺼도 데이터는 `salesflow.db` 에 남습니다.

## 5. 검증 범위

- 가짜 Kafka(메모리 큐)로 백엔드 자동 점검 106개, 스레드 동작 점검 16개(consumer + 시뮬레이터 + 동시 조회), 실제 브라우저(Chromium) 자동 점검 통과.
- 진짜 Kafka/Docker 는 개발 환경 제약으로 직접 실행하지 못했습니다. 처음 실행할 때 `python check_kafka.py` 로 먼저 확인하세요.

## 6. Kafka 이벤트 형식

```json
{
  "event_id": "고유 ID (중복 처리 방지용)",
  "event_type": "CREATE | UPDATE | DAY_CLOSE",
  "opportunity_id": "영업 건 ID (DAY_CLOSE 에는 없음)",
  "data": {"sales_agent": "...", "product": "...", "account": "...",
           "deal_stage": "...", "engage_date": "...", "close_date": "...", "close_value": 0},
  "event_time": "2017-12-31 12:00:00",
  "source": "web | simulator"
}
```
DAY_CLOSE 는 `data` 에 `{"date": "YYYY-MM-DD"}` 만 들어갑니다.
