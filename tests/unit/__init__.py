"""엔진 단위 시험. 이 꾸러미를 읽을 때 src 를 import 경로에 더한다."""
import os
import sys

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "src")
if SRC not in sys.path:
    sys.path.insert(0, SRC)
