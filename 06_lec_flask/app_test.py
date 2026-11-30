import pickle
from sklearn.model_selection import train_test_split
from tensorflow.keras.preprocessing.text import Tokenizer

import pandas as pd
import numpy as np

# --------- 원본 + 인코딩(패딩) 데이터
train = pd.read_csv("./ratings_train_encoded_df.csv")
print (train.head(2))

clean_sent_list = train.loc[[0, 1, 2], "document"].values
print(clean_sent_list)

# --------- 학습 데이터 전처리 가공에 사용한 토크나이저
tk = Tokenizer()

with open ("./ratings_tokenizer.pkl", "rb") as f:
    tk = pickle.load(f)

tk.fit_on_texts(clean_sent_list)
encoded = tk.texts_to_sequences(clean_sent_list)
print(f"인코딩 : {encoded}")

# --------- 학습에 사용된 모델 로드
from tensorflow.keras.models import load_model
model = load_model("./lec13_best_lstm_model_02_loss_0.3774.keras")
print(model.summary())