# 하향식 방식(그룹 2)의 분류 경로 선택을 확인하는 시험 파일이다.
# 작은 분류표와 모의 응답을 입력하여 실제 처리 함수의 결과·오류·기록을 검증한다.
import json
import unittest

from core.methods.category_tree import CategoryTree, Task, classify


# 상위 후보 선택·끝 경로 비교·응답 검증을 모의 모델로 확인하는 시험 묶음이다.
class CategoryTreeTest(unittest.TestCase):
    # 각 시험에 필요한 작은 분류표를 만들어 시험 객체에 보관한다.
    def setUp(self):
        # 1. 시험용 경로와 분류코드를 준비한다.
        self.tree = CategoryTree(
            [("Outdoor", "Camping"), ("Sports", "Mountain bikes"), ("Sports", "Road bikes")],
            depth=2,
        )

    # 두 번째 상위 후보가 최종 선택될 수 있고 중복 상품의 원본 행번호가 보존되는지 검증한다.
    def test_second_root_can_win(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        model_calls = []

        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(prompt, schema):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            requests = json.loads(prompt.split("\n", 1)[1])
            model_calls.extend(requests)
            return {"results": [
                {"id": item["id"], "choices": list(range(item["count"])) if item["phase"] != "final" else [1]}
                for item in requests
            ]}, "test-model"

        tasks = [Task(3, "MTB 29-inch", self.tree, "1way", "test-model", "fixture")]
        tasks.extend(Task(row, "MTB 29-inch", self.tree, "2way", "test-model", "fixture") for row in [3, 9])
        first, second, duplicate = classify(tasks, model)
        self.assertEqual(first["selected_path"], ["Outdoor", "Camping"])
        self.assertEqual(second["top_candidates"], ["Outdoor", "Sports"])
        self.assertEqual(second["leaf_decisions"], [["Outdoor", "Camping"], ["Sports", "Mountain bikes"]])
        self.assertEqual(second["selected_path"], ["Sports", "Mountain bikes"])
        self.assertEqual(second["mapping_row"], 1)
        self.assertEqual(duplicate["reused_from_row"], 3)
        self.assertEqual(duplicate["row_id"], 9)
        self.assertEqual([item["phase"] for item in model_calls], ["top", "top", "child", "final"])

    # 중복된 선택 위치를 모의 응답으로 주어 분류 결과가 오류로 남는지 검증한다.
    def test_duplicate_model_choices_rejected(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(prompt, schema):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            return {"results": [{"id": 0, "choices": [0, 0]}]}, "test-model"

        trace, = classify([Task(7, "MTB", self.tree, "2way", "test-model", "fixture")], model)
        self.assertIn("invalid", trace["error"])
        self.assertIsNone(trace["selected_path"])

    # 응답 누락을 모의 입력으로 주어 임의 분류 경로가 생기지 않는지 검증한다.
    def test_missing_answer_is_not_a_choice(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(prompt, schema):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            return {"results": []}, "test-model"

        trace, = classify([Task(7, "MTB", self.tree, "1way", "test-model", "fixture")], model)
        self.assertIn("missing", trace["error"])
        self.assertIsNone(trace["selected_path"])

    # 상위 후보가 하나일 때 경로 수 축소 기록과 하위 선택이 유지되는지 검증한다.
    def test_single_root_uses_one_path_and_records_degradation(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        tree = CategoryTree([("Sports", "Bikes"), ("Sports", "Boats")], depth=2)
        phases = []

        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(prompt, schema):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            items = json.loads(prompt.split("\n", 1)[1])
            phases.extend(item["phase"] for item in items)
            return {"results": [{"id": 0, "choices": [0]}]}, "test-model"

        trace, = classify([Task(7, "MTB", tree, "2way", "test-model", "fixture")], model)
        self.assertEqual(trace["degradation"], "only_one_top_candidate")
        self.assertEqual(trace["selected_path"], ["Sports", "Bikes"])
        self.assertEqual(trace["top_candidates"], ["Sports"])
        self.assertEqual(phases, ["child"])
        self.assertIsNone(trace["error"])

    # 더 깊은 하위 항목이 있어도 등록된 짧은 끝 경로를 선택할 수 있는지 검증한다.
    def test_variable_depth_leaf_can_win_against_deeper_leaf(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        tree = CategoryTree([
            ("Sports", "Bikes", ""),
            ("Sports", "Bikes", "Mountain Bikes"),
            ("Home", "Decor", ""),
        ], depth=3)

        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(prompt, schema):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            items = json.loads(prompt.split("\n", 1)[1])
            choices = []
            for item in items:
                options = item["options"]
                indices = list(range(item["count"]))
                if item["parent_path"] == ["Sports", "Bikes"]:
                    self.assertEqual(options[1], {"registered_leaf_path": ["Sports", "Bikes"]})
                    indices = [1]
                choices.append({"id": item["id"], "choices": indices})
            return {"results": choices}, "test-model"

        trace, = classify([Task(7, "Generic bike", tree, "2way", "test-model", "fixture")], model)
        self.assertEqual(trace["leaf_decisions"], [["Sports", "Bikes"], ["Home", "Decor"]])
        self.assertEqual(trace["selected_path"], ["Sports", "Bikes"])
        self.assertEqual(trace["mapping_row"], 0)

    # 선택 가능한 루트가 없는 분류표에서 모델을 부르지 않고 오류가 남는지 검증한다.
    def test_empty_catalog_is_error(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        tree = CategoryTree([("", ""), ("", "Orphan")], depth=2)

        # 시험용 프롬프트와 스키마를 받아 정해진 모의 응답을 돌려주거나 예상 밖 호출을 검출한다.
        def model(*args):
            # 1. 실제 AI 요청 없이 해당 시험의 응답 조건을 재현한다.
            self.fail("Model should not see a catalog without roots")

        trace, = classify([Task(7, "MTB", tree, "2way", "test-model", "fixture")], model)
        self.assertIn("no selectable root", trace["error"])
        self.assertIsNone(trace["selected_path"])


if __name__ == "__main__":
    unittest.main()

