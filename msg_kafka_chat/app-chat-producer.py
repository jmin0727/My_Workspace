# 최상단에 두기
from gevent import monkey
monkey.patch_all()

from flask import Flask, render_template
from flask_socketio import SocketIO
from kafka import KafkaConsumer, KafkaProducer
import threading
import json

app = Flask(__name__, template_folder='templates', static_folder='static')
socketio = SocketIO(app, async_mode='gevent', cors_allowed_origins="*")

# 메시지 저장을 위한 리스트
chat_messages = []
MAX_MESSAGES = 50

# 카프카 프로듀서 생성 (웹에서 보낸 메시지를 카프카로 전송하기 위함)
print("Kafka Chat Producer 시작됨...")
producer = KafkaProducer(
    bootstrap_servers='localhost:9092',
    value_serializer=lambda v: json.dumps(v).encode('utf-8')
)  # value_serializer = 직렬화

# 1. 카프카로부터 메시지를 읽어서 웹소켓으로 브로드캐스팅하는 스레드
def consume_messages():
    print("Kafka Chat Consumer 시작됨...")
    consumer = KafkaConsumer(
        'chat-topic',
        bootstrap_servers='localhost:9092',
        auto_offset_reset='latest',
        enable_auto_commit=True,
        group_id='flask-chat-group',
        value_deserializer=lambda x: json.loads(x.decode('utf-8'))
    )  # value_deserializer = 역직렬화

    for message in consumer:
        chat_data = message.value
        print("카프카 수신:", chat_data)

        # 메모리에 최신 메시지 저장 (새로고침 시 대화 내역 유지용)
        chat_messages.append(chat_data)
        if len(chat_messages) > MAX_MESSAGES:
            chat_messages.pop(0)

# 2. 웹 브라우저(클라이언트)에서 보낸 채팅 메시지를 받는 웹소켓 이벤트
@socketio.on('SEND_MESSAGE')
def handle_send_message(data):
    print("웹브라우저가 보낸 메시지 수신:", data)

    # 즉시 화면에 전송
    socketio.emit('RECEIVE_MESSAGE', data)

    # 카프카로 전송
    try:
        producer.send('chat-topic', value=data)
        producer.flush()
    except Exception as e:
        print("카프카 전송 실패:", e)

@app.route('/')
def index():
    # 최초 접속 시 기존에 쌓인 채팅 로그를 가지고 들어가도록 설정
    return render_template('chat_index_consumer.html', history=chat_messages)

if __name__ == '__main__':
    # 카프카 컨슈머 스레드 실행
    thread = threading.Thread(target=consume_messages)
    thread.daemon = True
    thread.start()

    socketio.run(app, host='0.0.0.0', port=5577, debug=False, allow_unsafe_werkzeug=True)

# 브라우저 : http://127.0.0.1:5577/?user=hong, http://127.0.0.1:5577/?user=kim