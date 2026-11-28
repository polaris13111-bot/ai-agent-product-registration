# 분류 에이전트의 여러 분류 방식을 같은 입력으로 비교하는 명령행 실행기이다.
# 상품 원본·분류표·실험 설정을 읽어 행별 선택 기록과 호출·사용량·방식별 비교를 JSONL로 저장한다.
import argparse
from collections import Counter
from itertools import combinations
import json
from pathlib import Path
from time import perf_counter

from core.methods.tree import apply_tree
from core.model_transport import DEFAULT_MODEL, make_transport
from core.pipeline import CATEGORY_JOBS, catalog_sha256, mapping_groups, read_products
from core.utils.io import read_table


# CLI에서 보고된 토큰 지표를 집계하며 미보고 지표는 None으로 유지한다.
CLI_TOKEN_FIELDS = ("input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens",
                    "reasoning_output_tokens", "total_input_plus_output_tokens", "tokens_used")


# 출력 스트림과 자료를 받아 JSON 한 줄로 기록하고 즉시 반영한다.
def _jsonl(stream, data):
    # 1. 한글을 유지한 JSON 뒤에 줄바꿈을 붙인다.
    stream.write(json.dumps(data, ensure_ascii=False) + "\n")
    stream.flush()


# 같은 상품·분류표와 비교 설정을 받아 방식별 결과를 기록하고 성공 여부를 반환한다.
def run_comparison(input_path, mapping_dir, malls, output, model, batch_size=12, limit=None,
                   modes=("1way", "2way"), transport=None, input_recipe=None, counterbalance=False):
    # 1. 비교할 상품 범위와 판매처별 분류표를 준비한다.
    if not 1 <= batch_size <= 12:
        raise ValueError("batch size must be between 1 and 12")
    if len(set(modes)) != len(modes) or not modes or set(modes) - {"1way", "2way", "retrieval"}:
        raise ValueError("Choose distinct modes from 1way, 2way, retrieval")
    if input_recipe not in {None, "abd"}:
        raise ValueError("Input recipe must be abd or the catalog recipe")
    # 2. 상품 범위와 비교에 사용할 입력 열을 결정한다.
    data = read_products(input_path)
    if input_recipe == "abd" and data.shape[1] < 4:
        raise ValueError("A+B+D 분류 입력에 필요한 열이 없습니다.")
    if limit is not None:
        original_rows = data.attrs["source_rows"][:limit]
        data = data.iloc[:limit].copy()
        data.attrs["source_rows"] = original_rows
    catalog_paths = {}
    # 3. 판매처마다 실험에 사용할 상품 분류표가 정확히 하나인지 확인한다.
    for mall in malls:
        groups = mapping_groups(mapping_dir, mall)
        catalog = [(method, meta, path)
                   for (job, method), files in groups.items()
                   if job == CATEGORY_JOBS[mall] and method.endswith("TREE")
                   for meta, path in files if meta["mall"].lower() == mall]
        if len(catalog) != 1:
            raise ValueError(f"{mall}: expected one category tree, found {len(catalog)}")
        method, meta, path = catalog[0]
        catalog_paths[mall] = method, meta, path, catalog_sha256(path)
    transport = transport if transport is not None else make_transport(model)

    # 4. 순서 효과를 나누는 설정이면 두 번째 판매처부터 번갈아 방식 순서를 뒤집는다.
    run_order = {
        mall: list(reversed(modes)) if counterbalance and index % 2 else list(modes)
        for index, mall in enumerate(catalog_paths)
    }
    paired = {}
    runs = []
    output = Path(output)
    # 5. 새 출력 파일을 만들고 입력·분류표 해시와 실행 조건을 기록한다.
    with output.open("x", encoding="utf-8") as stream:
        _jsonl(stream, {
            "record": "experiment", "model_requested": model, "modes": list(modes),
            "input": str(input_path), "input_sha256": catalog_sha256(input_path), "rows": len(data),
            "reviewed_csv": None, "batch_size": batch_size, "run_order": run_order,
            "catalogs": {mall: {"path": str(path), "sha256": digest,
                                                        "recipe": meta["recipe"],
                                                        "input_excel_columns": list((input_recipe or meta["recipe"]).upper())}
                         for mall, (_, meta, path, digest) in catalog_paths.items()},
        })
        # 6. 같은 판매처 분류표에 각 비교 방식을 차례로 적용한다.
        for mall, (method, meta, path, digest) in catalog_paths.items():
            mapping = read_table(path)
            for mode in run_order[mall]:
                started = perf_counter()
                records = []
                write_seconds = 0

                # 한 상품의 분류 기록을 받아 방식별 비교 자료와 JSONL 출력에 추가한다.
                def save_trace(trace):
                    # 1. 원본 행번호를 기준으로 각 방식의 결과를 묶는다.
                    nonlocal write_seconds
                    records.append(trace)
                    paired.setdefault((mall, trace["row_id"]), {})[mode] = trace
                    write_start = perf_counter()
                    _jsonl(stream, {"record": "classification", "mall": mall, **trace})
                    write_seconds += perf_counter() - write_start

                # 7. 실제 분류는 apply_tree에 맡기고 상품 기록은 save_trace로 받는다.
                apply_tree(data, mapping, job_name=meta["job"], recipe=meta["recipe"],
                           depth=int(method.removesuffix("TREE")), llm_model=model,
                           transport=transport, mode=mode, batch_size=batch_size,
                           mapping_name=f"{mall}/{path.name}", trace_sink=save_trace,
                           input_recipe=input_recipe, mall=mall, catalog_sha256=digest)
                # 8. 기록 저장 시간을 제외한 실행 시간과 중복을 제거한 모델 호출을 집계한다.
                wall_seconds = perf_counter() - started - write_seconds
                calls = {step["batch_call"]: step for trace in records for step in trace["decisions"]
                         if "batch_call" in step}
                for batch_call, step in sorted(calls.items()):
                    _jsonl(stream, {"record": "call", "mall": mall, "mode": mode, "batch_call": batch_call,
                                    **{key: step.get(key) for key in ("call_id", "phase", "model_reported",
                                       "model_call_seconds", "codex_cli_seconds", "model_identity_source",
                                       "provider", "exit_code", *CLI_TOKEN_FIELDS)}})
                # 9. 성공·검토 필요·오류 수와 모델 사용량을 방식별로 저장한다.
                statuses = Counter(trace["status"] for trace in records)
                token_values = {field: [step[field] for step in calls.values() if step.get(field) is not None]
                                for field in CLI_TOKEN_FIELDS}
                run = {"mall": mall, "mode": mode, "elapsed_seconds": wall_seconds, "rows": len(records),
                       "unique_effective_inputs": len({trace["effective_input"] for trace in records}),
                       "reused_rows": sum("reused_from_row" in trace for trace in records),
                       "classified": statuses["classified"], "review_required": statuses["review_required"],
                       "errors": statuses["error"], "unique_model_calls": len(calls),
                       "reported_token_calls": len(token_values["tokens_used"]),
                       "cli_reported_tokens_used_sum": sum(token_values["tokens_used"]) if token_values["tokens_used"] else None,
                       "cli_token_sums": {field: sum(values) if values else None for field, values in token_values.items()},
                       "cli_token_reporting_calls": {field: len(values) for field, values in token_values.items()},
                       "cli_seconds": sum(step.get("codex_cli_seconds", 0) for step in calls.values()),
                       "model_call_seconds": sum(step["model_call_seconds"] for step in calls.values()),
                       "model_successes": sum(trace["status"] == "classified" and bool(trace["model_reported"])
                                              for trace in records)}
                runs.append(run)
                _jsonl(stream, {"record": "run", **run})
                print(f"{mall} {mode}: {run['classified']}/{run['rows']} classified, "
                      f"{run['review_required']} review required, {run['errors']} errors; "
                      f"{wall_seconds:.1f}s", flush=True)

        pairs = []
        # 10. 방식 쌍마다 같은 원본 행의 상태와 선택 경로 차이를 비교한다.
        for left_mode, right_mode in combinations(modes, 2):
            statuses = Counter()
            different_paths = 0
            paired_model_results = 0
            for outcomes in paired.values():
                left, right = outcomes[left_mode], outcomes[right_mode]
                statuses[f"{left['status']}->{right['status']}"] += 1
                if left["status"] == right["status"] == "classified":
                    different_paths += left["selected_path"] != right["selected_path"]
                    paired_model_results += bool(left["model_reported"] and right["model_reported"])
            pairs.append({"from_mode": left_mode, "to_mode": right_mode, "paired_rows": len(paired),
                          "status_counts": dict(statuses), "different_classified_paths": different_paths,
                          "paired_model_results": paired_model_results})
        summary = {"record": "summary", "pairs": pairs}
        if len(pairs) == 1:
            summary.update(paired_model_results=pairs[0]["paired_model_results"],
                           different_paths=pairs[0]["different_classified_paths"])
        _jsonl(stream, summary)
    # 11. 어느 실행에도 오류가 없을 때 성공으로 반환한다.
    return all(run["errors"] == 0 for run in runs)


# 명령행 문자열을 받아 양의 정수로 변환하며 1 미만이면 오류를 낸다.
def positive_int(raw):
    # 1. 정수 변환 뒤 양수 조건을 검사한다.
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("Use a positive integer")
    return value


# 명령행의 입력 경로·비교 방식·모델 설정을 받아 비교 실행의 종료 코드를 반환한다.
def main():
    # 1. 실험 인자를 정의하고 사용자가 지정한 값을 읽는다.
    parser = argparse.ArgumentParser(description="Compare retail category modes on the same inputs.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--mapping-dir", type=Path, required=True)
    parser.add_argument("--malls", nargs="+", choices=tuple(CATEGORY_JOBS), default=list(CATEGORY_JOBS))
    parser.add_argument("--out", type=Path, required=True, help="A new JSONL output file.")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--batch-size", type=positive_int, default=12)
    parser.add_argument("--limit", type=positive_int)
    mode_args = parser.add_mutually_exclusive_group()
    mode_args.add_argument("--mode", choices=["both", "1way", "2way", "retrieval"], default="both")
    mode_args.add_argument("--modes", nargs="+", choices=["1way", "2way", "retrieval"])
    parser.add_argument("--input-recipe", choices=["abd"], help="Use A, B and D in every compared mode.")
    parser.add_argument("--counterbalance", action="store_true", help="Reverse mode order for every second mall.")
    arguments = parser.parse_args()
    # 2. 단일 방식 또는 복수 방식 설정을 정리해 비교 실행기에 전달한다.
    modes = tuple(arguments.modes) if arguments.modes else (
        ("1way", "2way") if arguments.mode == "both" else (arguments.mode,)
    )
    success = run_comparison(arguments.input, arguments.mapping_dir, list(dict.fromkeys(arguments.malls)),
                             arguments.out, arguments.model, arguments.batch_size, arguments.limit, modes,
                             input_recipe=arguments.input_recipe, counterbalance=arguments.counterbalance)
    return 0 if success else 2


if __name__ == "__main__":
    raise SystemExit(main())

