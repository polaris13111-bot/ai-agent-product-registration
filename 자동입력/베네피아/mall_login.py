# -*- coding: utf-8 -*-
# 베네피아 자동 입력 모듈의 판매처 설정을 읽고 저장한다.
# 모듈 옆 malls.json 또는 지정한 설정 경로를 사용하며 실행자가 준비한 설정을 호출부에 전달한다.
import json
import os

# 설정 파일 위치는 이 모듈을 기준으로 계산하며 공개 저장소에는 실제 설정 파일이 없다.
MALLS_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "malls.json")


# 설정 파일 경로를 받아 판매처 설정 목록을 반환하며 파일이 없으면 오류를 낸다.
def load_malls(json_path=None):
    # 1. 지정 경로 또는 모듈 옆 malls.json을 찾는다.
    path = json_path or MALLS_JSON
    if not os.path.exists(path):
        raise FileNotFoundError(f"malls.json 없음: {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# 판매처 설정 목록과 경로를 받아 한글을 유지한 JSON 파일로 저장한다.
def save_malls(malls, json_path=None):
    # 1. 지정 경로 또는 기본 설정 파일에 기록한다.
    path = json_path or MALLS_JSON
    with open(path, "w", encoding="utf-8") as f:
        json.dump(malls, f, ensure_ascii=False, indent=2)
