import os
# 0: 모든 로그 출력, 1: INFO 로그 숨김, 2: WARNING 로그 추가 숨김, 3: ERROR 로그만 출력
os.environ['TF_CPP_MIN_LOG_LEVEL'] = '3'
os.environ['TF_ENABLE_ONEDNN_OPTS'] = '0'

import numpy as np
print(np.__version__)

import torch;
print('Torch:', torch.__version__);
print('CUDA:', torch.version.cuda);
print('GPU:', torch.cuda.is_available());
print('Device:', torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'NONE')

import tensorflow as tf
print('TensorFlow:', tf.__version__)
print('GPU:', tf.config.list_physical_devices('GPU'))


import ultralytics
print(ultralytics.__version__)