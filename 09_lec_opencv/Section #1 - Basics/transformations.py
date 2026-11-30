#pylint:disable=no-member

import cv2 as cv
import numpy as np

img = cv.imread('../Resources/Photos/park.jpg')
cv.imshow('Park', img)

# Translation
def translate(img, x, y):
    transMat = np.float32([[1,0,x],[0,1,y]])
    dimensions = (img.shape[1], img.shape[0])
    return cv.warpAffine(img, transMat, dimensions)

# -x --> Left
#  x --> Right
# -y --> Up
#  y --> Down

translated = translate(img, -100, 100)    # 왼쪽으로 이동 후 아래로 내리기
cv.imshow('Translated', translated)

# Rotation
def rotate(img, angle, rotPoint=None):
    (height,width) = img.shape[:2]    # [0-세로, 1-가로, 2-채널수]

    if rotPoint is None:
        rotPoint = (width//2,height//2)

    # 각도(+) 반시계  /  각도(-) 시계
    rotMat = cv.getRotationMatrix2D(rotPoint, angle, 1.0)    # (중심점, 각도, 배율)
    dimensions = (width,height)

    return cv.warpAffine(img, rotMat, dimensions)

rotated = rotate(img, -45)    # --- 시계 방향으로 45도 회전
cv.imshow('Rotated', rotated)

rotated_rotated = rotate(img, -90)
cv.imshow('Rotated Rotated', rotated_rotated)

# Resizing
resized = cv.resize(img, (500,500), interpolation=cv.INTER_CUBIC)
cv.imshow('Resized', resized)

# Flipping : 대칭
# 0 : 상하대칭  /  1 : 좌우대칭  /  -1 : 상하좌우대칭 이동
flip = cv.flip(img, -1)
cv.imshow('Flip', flip)

# Cropping
cropped = img[200:400, 300:400]
cv.imshow('Cropped', cropped)


cv.waitKey(0)