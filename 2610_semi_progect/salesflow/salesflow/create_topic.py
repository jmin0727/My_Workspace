# create_topic.py
# ------------------------------------------------------------
# Kafka 에 deal-events 토픽(이벤트가 흐르는 통로)을 만듭니다. (처음 한 번만 실행)
# 이미 있으면 "이미 있습니다" 라고 알려 주고 끝납니다.
#
# 파티션 1개로 만드는 이유: 이벤트가 보낸 순서대로 처리되어야 하기 때문입니다.
#   (예: 영업 건 '등록' 이벤트가 '수정' 이벤트보다 먼저 처리돼야 함, '하루 끝(DAY_CLOSE)'도 그날 이벤트 뒤에 처리돼야 함)
#
# 실행:  python create_topic.py
# 대신 Kafka 명령어로 만들 수도 있습니다: (docker 로 켠 경우)
#   docker exec salesflow-kafka /opt/kafka/bin/kafka-topics.sh --create --topic deal-events --bootstrap-server localhost:9092 --partitions 1 --replication-factor 1
# ------------------------------------------------------------
import time

from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import TopicAlreadyExistsError

from config import KAFKA_SERVER, KAFKA_TOPIC
from utils import kafka_is_up


def main():
    if not kafka_is_up():
        print(f"Kafka 서버({KAFKA_SERVER})에 연결할 수 없습니다.")
        print("  - Docker 를 쓴다면:  docker compose up -d   후 docker compose ps 에서 healthy 가 될 때까지 기다리세요.")
        return

    # 서버가 막 켜진 직후에는 포트는 열려 있어도 아직 준비가 안 됐을 수 있어서, 몇 번 다시 시도합니다.
    for attempt in range(1, 11):
        admin = None
        try:
            admin = KafkaAdminClient(bootstrap_servers=KAFKA_SERVER)
            admin.create_topics([NewTopic(name=KAFKA_TOPIC, num_partitions=1, replication_factor=1)])
            print(f"토픽 '{KAFKA_TOPIC}' 을(를) 만들었습니다.")
            return
        except TopicAlreadyExistsError:
            print(f"토픽 '{KAFKA_TOPIC}' 은(는) 이미 있습니다. 그대로 사용하면 됩니다.")
            return
        except Exception as e:
            print(f"[{attempt}/10] 아직 준비되지 않았습니다 ({type(e).__name__}). 3초 뒤 다시 시도합니다...")
            time.sleep(3)
        finally:
            if admin is not None:
                admin.close()

    print("토픽을 만들지 못했습니다. docker compose logs kafka 로 서버 로그를 확인하세요.")


if __name__ == "__main__":
    main()
