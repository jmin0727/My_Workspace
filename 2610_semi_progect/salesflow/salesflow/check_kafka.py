# check_kafka.py
# ------------------------------------------------------------
# Kafka 가 제대로 연결되는지 '메시지 하나를 보내고 다시 받아 보는' 점검 프로그램입니다.
# 프로젝트를 처음 돌리기 전에 한 번 실행해 보세요. 어디서 막히는지 알려 줍니다.
#
#   1) 서버 접속 (localhost:9092)
#   2) 토픽 목록 조회
#   3) 시험용 토픽(salesflow-selftest)에 메시지 전송
#   4) 같은 메시지를 다시 읽어 오기
#
# 실행:  python check_kafka.py
# ------------------------------------------------------------
import json
import time
import uuid

import kafka
from kafka import KafkaConsumer, KafkaProducer
from kafka.admin import KafkaAdminClient, NewTopic
from kafka.errors import TopicAlreadyExistsError

from config import KAFKA_SERVER, KAFKA_TOPIC
from utils import kafka_is_up

TEST_TOPIC = "salesflow-selftest"


def step(number, text):
    print(f"[{number}/4] {text} ... ", end="", flush=True)


def main():
    print(f"kafka-python 버전: {kafka.__version__}, 접속 주소: {KAFKA_SERVER}\n")

    step(1, "서버 접속")
    if not kafka_is_up():
        print("실패")
        print("  -> Kafka 가 꺼져 있습니다. docker compose up -d 를 실행하고, docker compose ps 에서 healthy 를 확인하세요.")
        print("  -> Docker Desktop(윈도우/맥)이 실행 중인지도 확인하세요.")
        return
    print("OK")

    step(2, "토픽 목록 조회")
    try:
        admin = KafkaAdminClient(bootstrap_servers=KAFKA_SERVER)
        topics = admin.list_topics()
        try:
            admin.create_topics([NewTopic(name=TEST_TOPIC, num_partitions=1, replication_factor=1)])
        except TopicAlreadyExistsError:
            pass
        admin.close()
    except Exception as e:
        print(f"실패 ({type(e).__name__}: {e})")
        print("  -> 서버가 막 켜졌다면 30초쯤 기다렸다가 다시 실행하세요.")
        return
    print("OK")
    print(f"      {KAFKA_TOPIC} 토픽: " + ("있음" if KAFKA_TOPIC in topics else "없음 -> python create_topic.py 로 만드세요"))

    step(3, "시험 메시지 전송")
    marker = uuid.uuid4().hex
    try:
        producer = KafkaProducer(bootstrap_servers=KAFKA_SERVER,
                                 value_serializer=lambda v: json.dumps(v).encode("utf-8"))
        producer.send(TEST_TOPIC, value={"marker": marker}).get(timeout=10)
        producer.flush()
        producer.close()
    except Exception as e:
        print(f"실패 ({type(e).__name__}: {e})")
        print("  -> docker-compose.yml 의 KAFKA_ADVERTISED_LISTENERS 가 localhost:9092 인지 확인하세요.")
        return
    print("OK")

    step(4, "시험 메시지 읽기")
    try:
        consumer = KafkaConsumer(TEST_TOPIC, bootstrap_servers=KAFKA_SERVER, group_id=None,
                                 auto_offset_reset="earliest", consumer_timeout_ms=15000,
                                 value_deserializer=lambda x: json.loads(x.decode("utf-8")))
        found = False
        deadline = time.time() + 20
        for message in consumer:
            if message.value.get("marker") == marker:
                found = True
                break
            if time.time() > deadline:
                break
        consumer.close()
    except Exception as e:
        print(f"실패 ({type(e).__name__}: {e})")
        return
    print("OK" if found else "실패 (보낸 메시지를 못 찾았습니다)")

    if found:
        print("\n모두 정상입니다! 이제 python consumer.py / python app.py / python producer_sim.py 를 실행하세요.")


if __name__ == "__main__":
    main()
