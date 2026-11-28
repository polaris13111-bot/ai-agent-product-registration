# 분류 에이전트의 입력 열 적용 범위을 확인하는 시험 파일이다.
# 작은 분류표와 모의 응답을 입력하여 실제 처리 함수의 결과·오류·기록을 검증한다.
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from core.pipeline import run_batch


# 판매처·작업별로 A+B+D 입력 범위가 정확히 적용되는지 확인하는 시험 묶음이다.
class CategoryInputScopeTest(unittest.TestCase):
    # 판매처·작업·입력 열 사례를 실행해 A+B+D 설정의 적용 범위를 검증한다.
    def test_profile_is_exact_market_and_job_scope(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        for mall, job, columns, expected in [
            ("lgcns", "정보고시카테고리", ["컵", "브랜드", "", "유리 머그"], ["A"]),
            ("lgcns", "정보고시카테고리", ["컵", "브랜드", ""], ["A"]),
            ("benepia", "표준카테고리", ["컵", "브랜드", "", "유리 머그"], ["A", "B", "D"]),
            ("benepia", "정보고시카테고리", ["컵", "브랜드", "", "유리 머그"], ["A"]),
            ("bizmarket", "카테고리", ["컵", "브랜드", "", "유리 머그"], ["A", "B", "D"]),
        ]:
            with self.subTest(mall=mall, job=job, source_width=len(columns)), TemporaryDirectory() as directory:
                root = Path(directory)
                mapping = root / mall
                mapping.mkdir()
                pd.DataFrame({"1카테고리": ["컵", "주방"], "분류코드": [10, 20]}).to_csv(
                    mapping / f"{mall}_a_{job}_1TREE.csv", index=False, encoding="utf-8",
                )
                input_path = root / "input.xlsx"
                pd.DataFrame([["메타데이터"] + [""] * (len(columns) - 1), columns]).to_excel(input_path, index=False)

                # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
                def model(prompt, schema):
                    # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
                    requests = json.loads(prompt.split("\n", 1)[1])
                    result = ({"id": 0, "choices": [0]} if "phase" in requests[0]
                              else {"id": 0, "keywords": ["머그"]})
                    return {"results": [result]}, "mock"

                workbook, = run_batch(root, input_path, [mall], "mock", mode="1way", transport=model,
                                      input_recipe="abd", logger=lambda _: None)
                trace_file, = Path(workbook).parent.glob("*.jsonl")
                trace = json.loads(trace_file.read_text(encoding="utf-8"))
                self.assertEqual(trace["recipe"], "a")
                self.assertEqual(trace["input_excel_columns"], expected)
                self.assertEqual(trace["effective_input"], "컵\n브랜드\n유리 머그" if len(expected) == 3 else "컵")

