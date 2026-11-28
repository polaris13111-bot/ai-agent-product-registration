# 하향식 방식(그룹 2)의 옵션 유형 추론을 확인하는 시험 파일이다.
# 작은 분류표와 모의 응답을 입력하여 실제 처리 함수의 결과·오류·기록을 검증한다.
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import pandas as pd

from core.methods.infer import infer_search_and_options
from core.pipeline import run_batch
from core.utils.io import read_table


# 선택된 모델 호출 경로로 옵션 유형이 추론되고 결과 파일에 기록되는지 확인한다.
class OptionTypingTest(unittest.TestCase):
    # 기존 AI 설정이 꺼져 있어도 주입한 호출 객체로 옵션 유형을 추론하는지 검증한다.
    def test_explicit_transport_restores_option_typing_with_legacy_disabled(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        selected = []

        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(prompt, schema):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            selected.append((prompt, schema))
            return {"type": "색상"}, "gpt-6.2-sol"

        options = pd.DataFrame([
            ["카테고리", "", "", "상품", "모델", "", "", "", "", "빨강, 파랑"],
            ["다른 카테고리", "", "", "다른 상품", "다른 모델", "", "", "", "", "빨강, 파랑"],
            ["기타", "", "", "옵션 없음", "", "", "", "", "", ""],
        ])
        with patch.dict("os.environ", {"LLM_ENABLED": "0", "LLM_MODEL": "gpt-5.1"}), patch(
            "core.methods.infer._llm_chat_complete_openai"
        ) as legacy:
            result = infer_search_and_options(options, transport=model)
            legacy.assert_not_called()
        self.assertEqual(result["옵션유형[LLM]"].tolist(), ["색상", "색상", ""])
        self.assertEqual(result["옵션개수[공통]"].tolist(), [2, 2, 0])
        self.assertEqual(result["옵션유무[공통]"].tolist(), ["O", "O", "X"])
        self.assertEqual(len(selected), 1)
        self.assertIn('["빨강", "파랑"]', selected[0][0])

    # 잘못된 옵션 유형 응답을 빈 결과와 경고로 처리하고 다른 호출 경로를 쓰지 않는지 검증한다.
    def test_invalid_explicit_response_reports_failure_with_stale_env_enabled(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        options = pd.DataFrame([["상품", "", "", "", "", "", "", "", "", "빨강, 파랑"]])
        logs = []

        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(prompt, schema):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            return {"type": []}, "gpt-6.2-sol"

        with patch.dict("os.environ", {"LLM_ENABLED": "1", "LLM_MODEL": "gpt-5.1", "OPENAI_API_KEY": "<지움>"}), patch(
            "core.methods.infer._llm_chat_complete_openai"
        ) as legacy:
            result = infer_search_and_options(options, transport=model, logger=logs.append)
            legacy.assert_not_called()
        self.assertEqual(result["옵션유형[LLM]"].tolist(), [""])
        self.assertTrue(logs)



    # 모의 응답의 옵션 유형과 검색키워드가 원본 행번호와 함께 엑셀에 기록되는지 검증한다.
    def test_run_batch_writes_option_type_from_the_selected_transport(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        data = pd.DataFrame([
            ["메타데이터"] + [""] * 13,
            ["티셔츠", "브랜드", "", "티셔츠", "", 0, 0, 0, "한국", "빨강, 파랑", "", "", "무료", 0],
        ], columns=list("ABCDEFGHIJKLMN"))
        model_requests = []

        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(prompt, schema):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            model_requests.append(prompt)
            if schema["required"] == ["type"]:
                return {"type": "색상"}, "gpt-6.2-sol"
            return {"results": [{"id": 0, "keywords": ["티셔츠"]}]}, "gpt-6.2-sol"

        with TemporaryDirectory() as directory, patch.dict(
            "os.environ", {"APP_START_ROW": "3", "LLM_ENABLED": "0", "LLM_MODEL": "gpt-5.1"}
        ), patch("core.methods.infer._llm_chat_complete_openai") as legacy:
            root = Path(directory)
            workbook = root / "input.xlsx"
            data.to_excel(workbook, index=False)
            output, = run_batch(root, workbook, ["fixture"], "Sol", transport=model, logger=lambda _: None)
            row = read_table(output).iloc[0]
            legacy.assert_not_called()
        self.assertEqual(row["원본행"], 3)
        self.assertEqual(row["옵션유형[LLM]"], "색상")
        self.assertEqual(row["검색키워드[LLM]"], "티셔츠")
        self.assertEqual(len(model_requests), 2)
