# 분류 에이전트의 CLI 응답 해석을 확인하는 시험 파일이다.
# 작은 분류표와 모의 응답을 입력하여 실제 처리 함수의 결과·오류·기록을 검증한다.
import json
import unittest

from core.model_transport import ModelError
from core.sol_transport import _parse_events


# 시험 이벤트들을 받아 줄마다 하나의 JSON인 문자열로 반환한다.
def jsonl(*events):
    # 1. 이벤트를 JSON으로 바꾸어 줄바꿈으로 연결한다.
    return "\n".join(json.dumps(event) for event in events)


ANSWER = {"id": 3}
MESSAGE = {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(ANSWER)}}


# CLI 완료 이벤트와 답변의 일치·사용량 해석·도구 사용 거절을 확인한다.
class SolEventTest(unittest.TestCase):
    # 모의 CLI 사용량에서 캐시 제외 사용량과 전체 입력·출력 합계가 계산되는지 검증한다.
    def test_parse_confirmed_usage(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        event = {"type": "turn.completed", "usage": {
            "input_tokens": 18200, "cached_input_tokens": 17408, "cache_write_input_tokens": 0,
            "output_tokens": 15, "reasoning_output_tokens": 0,
        }}
        metrics = _parse_events(jsonl(MESSAGE, event), ANSWER)
        self.assertEqual(metrics["total_input_plus_output_tokens"], 18215)
        self.assertEqual(metrics["cached_input_tokens"], 17408)
        self.assertEqual(metrics["tokens_used"], 807)

    # 사용량 보고가 없어도 답변은 유지하되 지표를 미확인으로 두는지 검증한다.
    def test_missing_usage_keeps_result_but_marks_unknown(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        metrics = _parse_events(jsonl(MESSAGE, {"type": "turn.completed"}), ANSWER)
        self.assertTrue(all(value is None for value in metrics.values()))

    # 실패 이벤트·도구 실행·답변 불일치를 모델 오류로 거절하는지 검증한다.
    def test_failed_turn_tool_attempt_and_answer_conflict_rejected(self):
        # 1. 시험 조건을 구성하고 실제 함수의 결과를 기대값과 비교한다.
        completed = {"type": "turn.completed"}
        for event in ({"type": "error"}, {"type": "turn.failed"}, {"type": "item.started",
                                                                  "item": {"type": "command_execution"}}):
            with self.subTest(event=event), self.assertRaises(ModelError):
                _parse_events(jsonl(event, MESSAGE, completed), ANSWER)
        with self.assertRaisesRegex(ModelError, "differs"):
            _parse_events(jsonl(MESSAGE, completed), {"id": 4})

