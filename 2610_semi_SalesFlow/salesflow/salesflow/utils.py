# utils.py
# ------------------------------------------------------------
# 여러 파일에서 같이 쓰는 작은 도우미 함수 모음입니다.
# ------------------------------------------------------------
import socket
from datetime import datetime

from config import KAFKA_SERVER


def now_str():
    """지금 시각을 '2026-10-16 14:30:00' 형태의 문자열로 돌려줍니다."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def is_changed(old, new):
    """
    값이 바뀌었는지 비교합니다. (None, 숫자, 문자열을 모두 안전하게 비교)
      - 둘 다 None            -> 안 바뀜
      - 하나만 None           -> 바뀜
      - 둘 다 숫자            -> 숫자로 비교 (1054.0 과 1054 는 같은 값)
      - 그 외                 -> 문자열로 비교
    """
    if old is None and new is None:
        return False
    if old is None or new is None:
        return True
    if isinstance(old, (int, float)) and isinstance(new, (int, float)):
        return float(old) != float(new)
    return str(old) != str(new)


def kafka_is_up(timeout=2):
    """
    Kafka 서버(localhost:9092)에 접속이 되는지 확인합니다.
    kafka-python은 서버가 꺼져 있으면 30초쯤 기다렸다가 오류를 내기 때문에,
    그 전에 이 함수로 빠르게(2초) 확인해서 사용자에게 바로 알려주기 위한 용도입니다.
    (문제 기록 D-10)
    """
    host, port = KAFKA_SERVER.split(":")
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False
