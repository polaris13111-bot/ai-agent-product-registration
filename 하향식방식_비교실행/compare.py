# 비교 실험의 하향식 방식(그룹 2)을 포함해 한 경로·두 경로 방식을 실행한다.
# 같은 상품 원본과 분류표를 받아 방식별 경로·소요 시간·성공 수를 JSONL로 저장한다.
import argparse
import hashlib
import json
from pathlib import Path
from time import perf_counter

from core.methods.tree import apply_tree
from core.model_transport import DEFAULT_MODEL, make_transport
from core.pipeline import mapping_groups, read_products
from core.utils.io import read_table


# 비교할 판매처별 상품 분류 작업 이름을 지정한다.
CATEGORY_JOBS = {"benepia": "표준카테고리", "bizmarket": "카테고리"}


# 파일 경로를 받아 SHA-256 해시 문자열을 반환한다.
def _hash(path):
    # 1. 파일 내용을 바이너리로 읽어 해시를 계산한다.
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# 출력 스트림과 자료를 받아 JSON 한 줄로 기록하고 즉시 반영한다.
def _jsonl(stream, data):
    # 1. 한글을 유지한 JSON 뒤에 줄바꿈을 붙인다.
    stream.write(json.dumps(data, ensure_ascii=False) + "\n")
    stream.flush()


# 같은 상품·분류표와 비교 설정을 받아 방식별 결과를 기록하고 성공 여부를 반환한다.
def run_comparison(input_path, mapping_dir, malls, output, model, batch_size=12, limit=None,
                   modes=("1way", "2way"), transport=None):
    # 1. 비교할 상품 범위와 판매처별 분류표를 준비한다.
    data = read_products(input_path)
    # 2. 상품 수 제한이 있으면 원본 행번호도 같은 범위로 자른다.
    if limit is not None:
        original_rows = data.attrs["source_rows"][:limit]
        data = data.iloc[:limit].copy()
        data.attrs["source_rows"] = original_rows
    catalog_paths = {}
    # 3. 판매처마다 실험용 분류표를 하나씩 확정한다.
    for mall in malls:
        groups = mapping_groups(mapping_dir, mall)
        catalog = [(method, meta, path)
                   for (job, method), files in groups.items()
                   if job == CATEGORY_JOBS[mall] and method.endswith("TREE")
                   for meta, path in files if meta["mall"].lower() == mall]
        if len(catalog) != 1:
            raise ValueError(f"{mall}: expected one category tree, found {len(catalog)}")
        catalog_paths[mall] = catalog[0]
    transport = transport if transport is not None else make_transport(model)

    paired = {}
    runs = []
    output = Path(output)
    # 4. 입력과 분류표 해시·모델·입력 열 조합을 새 기록 파일에 저장한다.
    with output.open("x", encoding="utf-8") as stream:
        _jsonl(stream, {
            "record": "experiment", "model_requested": model, "modes": list(modes),
            "input": str(input_path), "input_sha256": _hash(Path(input_path)), "rows": len(data),
            "batch_size": batch_size, "catalogs": {mall: {"path": str(path), "sha256": _hash(path),
                                                        "recipe": meta["recipe"],
                                                        "input_excel_columns": list(meta["recipe"].upper())}
                                                 for mall, (_, meta, path) in catalog_paths.items()},
        })
        # 5. 같은 상품에 1way와 2way를 차례로 적용한다.
        for mall, (method, meta, path) in catalog_paths.items():
            mapping = read_table(path)
            for mode in modes:
                started = perf_counter()
                records = []

                # 한 상품의 분류 기록을 받아 방식별 비교 자료와 JSONL 출력에 추가한다.
                def save_trace(trace):
                    # 1. 원본 행번호를 기준으로 각 방식의 결과를 묶는다.
                    records.append(trace)
                    paired.setdefault((mall, trace["row_id"]), {})[mode] = trace
                    _jsonl(stream, {"record": "classification", "mall": mall, **trace})

                # 6. 분류는 apply_tree에 맡기고 행별 기록을 save_trace로 받는다.
                apply_tree(data, mapping, job_name=meta["job"], recipe=meta["recipe"],
                           depth=int(method.removesuffix("TREE")), llm_model=model,
                           transport=transport, mode=mode, batch_size=batch_size,
                           mapping_name=f"{mall}/{path.name}", trace_sink=save_trace)
                # 7. 오류 없이 모델 응답이 있는 상품 수와 소요 시간을 집계한다.
                success = sum(trace["error"] is None and bool(trace["model_reported"]) for trace in records)
                run = {"mall": mall, "mode": mode, "elapsed_seconds": perf_counter() - started,
                       "model_successes": success, "rows": len(records)}
                runs.append(run)
                _jsonl(stream, {"record": "run", **run})
                print(f"{mall} {mode}: {success}/{len(records)} model results; {run['elapsed_seconds']:.1f}s",
                      flush=True)
        # 8. 두 방식 모두 유효한 결과가 있는 상품끼리 선택 경로를 비교한다.
        valid_pairs = [
            outcomes for outcomes in paired.values()
            if len(outcomes) == 2 and all(
                not trace["error"] and trace["model_reported"] for trace in outcomes.values()
            )
        ]
        summary = {
            "record": "summary", "paired_model_results": len(valid_pairs),
            "different_paths": sum(outcomes["1way"]["selected_path"] != outcomes["2way"]["selected_path"]
                                   for outcomes in valid_pairs),
        }
        _jsonl(stream, summary)
    # 9. 모든 실행의 모든 행에 모델 성공 결과가 있을 때 성공을 반환한다.
    return all(run["model_successes"] == run["rows"] for run in runs)


# 명령행 문자열을 받아 양의 정수로 변환하며 1 미만이면 오류를 낸다.
def positive_int(raw):
    # 1. 정수 변환 뒤 양수 조건을 검사한다.
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError("Use a positive integer")
    return value


# 명령행 입력을 받아 비교 실행을 시작하고 성공 여부에 따른 종료 코드를 반환한다.
def main():
    # 1. 상품·분류표·판매처·모델·비교 방식 인자를 읽는다.
    parser = argparse.ArgumentParser(description="Compare category paths for 1way and 2way on the same inputs.")
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--mapping-dir", type=Path, required=True)
    parser.add_argument("--malls", nargs="+", choices=tuple(CATEGORY_JOBS), default=list(CATEGORY_JOBS))
    parser.add_argument("--out", type=Path, required=True, help="A new JSONL output file.")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--batch-size", type=positive_int, default=12)
    parser.add_argument("--limit", type=positive_int)
    parser.add_argument("--mode", choices=["both", "1way", "2way"], default="both")
    arguments = parser.parse_args()
    # 2. 비교할 방식을 정한 뒤 실행기에 전달한다.
    modes = ("1way", "2way") if arguments.mode == "both" else (arguments.mode,)
    success = run_comparison(arguments.input, arguments.mapping_dir, list(dict.fromkeys(arguments.malls)),
                             arguments.out, arguments.model, arguments.batch_size, arguments.limit, modes)
    return 0 if success else 2


if __name__ == "__main__":
    raise SystemExit(main())

