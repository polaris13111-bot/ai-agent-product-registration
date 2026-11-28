# 분류 에이전트의 후보 비교 알고리즘을 확인하는 시험 파일이다.
# 작은 분류표와 모의 응답을 입력하여 실제 처리 함수의 결과·오류·기록을 검증한다.
import csv
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import pandas as pd

from core.methods.category_tree import Task, classify
from core.methods.retrieval import Retrieval, ReviewedMappings
from core.methods.tree import apply_tree


MAPPING = [
    ("생활", "접시", ""),
    ("가구", "테이블", ""),
    ("운동", "산악자전거", ""),
    ("운동", "자전거", "자전거 장갑"),
] + [("전자", f"전자제품{i}", "") for i in range(24)]


# 분류표 객체와 상품명을 받아 후보 비교 시험용 Task 목록을 반환한다.
def tasks(tree, product="mtb"):
    # 1. 정해진 원본 행번호와 모의 모델명을 작업에 담는다.
    return [Task(3, product, tree, "retrieval", "mock", "test")]


# 후보 선택 함수를 받아 그 선택을 모델 응답 형식으로 감싸는 호출 함수를 반환한다.
def responding(select):
    # 1. 요청 JSON을 해석하는 모의 호출 함수를 구성한다.
    # 시험 프롬프트와 스키마를 받아 후보 선택 결과 및 모의 모델명을 반환한다.
    def call(prompt, schema):
        # 1. 공유 후보 목록 참조를 실제 목록으로 풀어 준다.
        payload = json.loads(prompt.split("\n", 1)[1])
        requests = payload["requests"] if isinstance(payload, dict) else payload
        for item in requests:
            if isinstance(item["options"], dict):
                item["options"] = payload["shared_options"][item["options"]["ref"]]
        return {"results": [{"id": item["id"], "choices": select(item)} for item in requests]}, "mock"
    return call


# 분류표 전체 검색·가지 탐색·후보 비교·검토 결과 재사용을 확인하는 시험 묶음이다.
class RetrievalTest(unittest.TestCase):
    # 각 시험에 필요한 작은 분류표를 만들어 시험 객체에 보관한다.
    def setUp(self):
        # 1. 시험용 경로와 분류코드를 준비한다.
        self.tree = Retrieval(MAPPING, 3, [str(row) for row in range(len(MAPPING))])

    # 전체 후보 비교에서 등록된 짧은 분류 경로와 원본 분류코드를 유지하는지 검증한다.
    def test_whole_catalog_keeps_registered_short_leaf(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        seen = []

        # 시험 요청 항목을 받아 산악자전거 후보의 ID 목록을 반환한다.
        def first(item):
            # 1. 요청을 기록하고 경로의 마지막 분류명을 확인한다.
            seen.append(item)
            return [entry["id"] for entry in item["options"] if entry["path"][-1] == "산악자전거"]

        trace, = classify(tasks(self.tree), responding(first))
        self.assertEqual(trace["selected_path"], ["운동", "산악자전거"])
        self.assertEqual(trace["mapping_row"], 2)
        self.assertEqual(trace["selected_code"], "2")
        self.assertEqual(len(seen), 1)
        self.assertEqual(len(seen[0]["options"]), len(MAPPING))

    # 낱말이 직접 겹치지 않는 상품도 전체 후보에 포함된 분류를 선택할 수 있는지 검증한다.
    def test_whole_catalog_recovers_nonliteral_heater_and_kitchen_candidates(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        rows = [("운동", f"골프 {n}") for n in range(225)]
        rows += [("가전", "계절가전"), ("주방", "조리기구")]
        tree = Retrieval(rows, 2, [str(index) for index in range(len(rows))])
        calls = []

        # 시험 상품명을 받아 해당 상품 종류에 맞춘 후보 ID 목록을 반환한다.
        def pick(item):
            # 1. 요청을 기록하고 기대 분류명을 고른다.
            calls.append(item)
            expected = "계절가전" if item["product"] == "온풍기" else "조리기구"
            return [entry["id"] for entry in item["options"] if entry["path"][-1] == expected]

        combined = tasks(tree, "온풍기") + tasks(tree, "칼 도마")
        first, second = classify(combined, responding(pick))
        self.assertEqual([first["mapping_row"], second["mapping_row"]], [225, 226])
        self.assertEqual({len(item["options"]) for item in calls}, {227})
        self.assertEqual(first["decisions"][0]["batch_call"], second["decisions"][0]["batch_call"])
        self.assertTrue(all(trace["retrieval_passes"][0]["reason"] == "whole_catalog"
                            for trace in [first, second]))

    # 큰 분류표에서 가지 후보와 점수가 양수인 전체 검색 후보가 합쳐지는지 검증한다.
    def test_large_catalog_routes_then_compares_branch_and_positive_global_candidates(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        rows = [("가전", "청소기", "스틱형"), ("가전", "청소기", ""),
                ("운동", "자전거", "mtb")]
        rows += [("정원", "잔디", f"zzq{n}") for n in range(255)]
        tree = Retrieval(rows, 3, [str(index) for index in range(len(rows))])

        # 시험 요청의 단계·상품·후보를 받아 시험 조건에 맞는 ID 목록을 반환한다.
        def choose(item):
            # 1. 현재 요청 단계에 맞춰 지정 후보 또는 선택 보류를 응답한다.
            options = item["options"]
            if item["phase"] == "retrieval_route":
                self.assertEqual({entry["path"][0] for entry in options}, {"가전", "운동", "정원"})
                return [entry["id"] for entry in options if entry["path"] == ["가전"]]
            self.assertEqual({entry["id"] for entry in options}, {0, 1, 2})
            return [0]

        trace, = classify(tasks(tree, "스틱형 진공청소기 mtb"), responding(choose))
        self.assertEqual(trace["selected_path"], ["가전", "청소기", "스틱형"])
        self.assertEqual([p["phase"] for p in trace["retrieval_passes"]], ["retrieval_route", "retrieval_final"])
        self.assertEqual(trace["retrieval_passes"][-1]["branch_candidate_count"], 2)

    # 서로 다른 탐색 단계가 섞여도 가지 선택 보류 후 전체 검색 후보를 비교하는지 검증한다.
    def test_mixed_retrieval_stages_and_route_abstention(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        rows = [("전자", "소형", "청소기"), ("전자", "소형", "가전")]
        rows += [("전자", "대형", f"xyz{n}") for n in range(255)]
        tree = Retrieval(rows, 3, [str(index) for index in range(len(rows))])

        # 시험 요청의 단계·상품·후보를 받아 시험 조건에 맞는 ID 목록을 반환한다.
        def choose(item):
            # 1. 현재 요청 단계에 맞춰 지정 후보 또는 선택 보류를 응답한다.
            if item["phase"] == "retrieval_final":
                return [0]
            if item["product"] == "청소기":
                return []
            return [item["options"][0]["id"]]

        trace1, trace2 = classify(tasks(tree, "청소기") + tasks(tree, "진공청소기"), responding(choose))
        self.assertEqual(trace1["retrieval_passes"][-1]["reason"], "route_abstained")
        self.assertEqual(trace1["mapping_row"], 0)
        self.assertEqual(trace2["mapping_row"], 0)
        self.assertEqual(trace1["decisions"][1]["batch_call"], trace2["decisions"][1]["batch_call"])
        self.assertEqual([item["phase"] for item in trace2["decisions"]],
                         ["retrieval_route", "retrieval_route", "retrieval_final"])

    # 빈 분류표 또는 후보 없음 상태가 모델 오류 대신 검토 필요로 기록되는지 검증한다.
    def test_empty_catalog_and_empty_global_candidates_are_review(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        trees = [Retrieval([], 2, []),
                 Retrieval([("정원", f"xyz{n}") for n in range(257)], 2, [""] * 257)]
        for tree in trees:
            with self.subTest(rows=len(tree.entries)):
                trace, = classify(tasks(tree, "흰색"), responding(lambda _: []))
                self.assertIsNone(trace["error"])
                self.assertEqual(trace["review_reason"], "no_registered_candidates")

    # 잘못된 ID·누락 응답·호출 실패가 추가 요청 없이 오류로 남는지 검증한다.
    def test_invalid_id_missing_answer_and_transport_error_never_retry(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        # 시험에서 모델 호출 실패를 재현하도록 예외를 발생시킨다.
        def fails(*args):
            # 1. 분류기가 호출 오류를 기록하는 경로를 만든다.
            raise RuntimeError("failed model")

        missing = lambda *args: ({"results": []}, "mock")
        for model in [responding(lambda _: [-1]), missing, fails]:
            with self.subTest(model=model):
                trace, = classify(tasks(self.tree), model)
                self.assertIsNotNone(trace["error"])
                self.assertIsNone(trace["review_reason"])
                self.assertEqual(len(trace["retrieval_passes"]), 1)

    # 후보가 하나여도 모델 판단을 거치고 최종 선택을 보류할 수 있는지 검증한다.
    def test_single_candidate_requires_model_and_can_abstain(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        tree = Retrieval([("운동",)], 1, ["19"])
        trace, = classify(tasks(tree), responding(lambda _: []))
        self.assertEqual(trace["review_reason"], "model_abstained_on_final_candidates")
        self.assertEqual(len(trace["decisions"]), 1)

    # 검토 결과 재사용에 판매처·분류표 해시·상품 입력 및 유일한 분류코드가 필요한지 검증한다.
    def test_reviewed_requires_all_keys_and_actual_unique_catalog_code(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        digest = "a" * 64
        with TemporaryDirectory() as directory:
            path = Path(directory) / "reviewed.csv"
            with path.open("w", encoding="utf-8", newline="") as stream:
                csv.writer(stream).writerows([ReviewedMappings.FIELDS,
                    ("mall", digest, "분류\n브랜드\nmtb", "2", "true"),
                    ("mall", digest, "조건이 다름", "1", "false"),
                    ("mall", digest, "잘못된 코드", "unknown", "true")])
            reviewed = ReviewedMappings(path)
        tree = Retrieval(MAPPING, 3, [str(row) for row in range(len(MAPPING))],
                         mall="mall", digest=digest, reviewed=reviewed)
        trace, = classify(tasks(tree, "분류\n브랜드\nmtb"), lambda *args: self.fail("reviewed made model call"))
        self.assertTrue(trace["reviewed_reuse"])
        self.assertEqual(trace["mapping_row"], 2)
        trace, = classify(tasks(tree, "잘못된 코드"), lambda *args: self.fail("invalid reviewed made model call"))
        self.assertIsNotNone(trace["error"])
        trace, = classify(tasks(tree, "조건이 다름"), responding(lambda item: [item["options"][0]["id"]]))
        self.assertNotIn("reviewed_reuse", trace)
        self.assertIsNone(reviewed.lookup("other", digest, "분류\n브랜드\nmtb"))
        self.assertIsNone(reviewed.lookup("mall", "b" * 64, "분류\n브랜드\nmtb"))

    # 같은 A+B+D 입력이 방식별로 전달되고 중복 상품의 원본 행번호가 보존되는지 검증한다.
    def test_same_abd_payload_for_modes_and_duplicate_source_rows_preserved(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        data = pd.DataFrame([["카테고리", "브랜드", "X", "제품"],
                             ["카테고리", "브랜드", "Y", "제품"],
                             ["카테고리", "브랜드", "Y", "다른제품"]])
        data.attrs["source_rows"] = [3, 5, 9]
        mapping = pd.DataFrame([("의류", "10"), ("운동", "20")], columns=["1카테고리", "분류코드"])
        for mode in ("1way", "retrieval"):
            traces = []

            # 시험의 첫 후보를 받아 방식에 맞는 ID 또는 위치 목록을 반환한다.
            def select(item):
                # 1. 사전 후보와 문자열 후보의 응답 표현을 구분한다.
                first = item["options"][0]
                return [first["id"] if isinstance(first, dict) else 0]

            output, _ = apply_tree(data, mapping, "카테고리", "a", depth=1,
                                   transport=responding(select), llm_model="mock", mode=mode,
                                   input_recipe="abd", mapping_name="mapping", trace_sink=traces.append)
            self.assertEqual([trace["row_id"] for trace in traces], [3, 5, 9])
            self.assertEqual(traces[1]["reused_from_row"], 3)
            self.assertNotIn("reused_from_row", traces[2])
            self.assertEqual(traces[0]["effective_input"], "카테고리\n브랜드\n제품")
            self.assertEqual(output.iloc[0]["카테고리_분류코드"], "10")
        with self.assertRaisesRegex(ValueError, "D"):
            apply_tree(data.iloc[:, :3], mapping, "카테고리", "a", depth=1,
                       transport=responding(lambda _: [0]), llm_model="mock", mode="retrieval",
                       input_recipe="abd", mapping_name="mapping")

    # 포장 표현보다 실제 상품 종류·동의어·재질의 일치가 높은 순위를 얻는지 검증한다.
    def test_product_type_beats_unrelated_packaging_matches(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        rows = [
            ("의류", "속옷세트"),
            ("완구", "블록 3종 세트"),
            ("주방", "밀폐용기(스텐레스)"),
            ("주방", "밀폐용기(플라스틱)"),
            ("주방", "칼"),
        ]
        tree = Retrieval(rows, 2, [str(index) for index in range(len(rows))])
        for product, expected in (("스테인레스 찬통 세트", 2), ("나이프 3종세트", 4)):
            with self.subTest(product=product):
                ranked = tree._rank(product)
                self.assertEqual(ranked[0][1].row, expected)

