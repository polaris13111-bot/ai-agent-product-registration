# 분류 에이전트의 파일 읽기부터 판매처별 결과 저장까지 연결한다.
# 상품 원본과 공통·판매처별 분류표를 읽어 분류 결과 엑셀 및 JSONL 선택 기록을 만든다.
# core/pipeline.py
import os, re, pandas as pd, datetime
import hashlib
import json
from pathlib import Path
from core.model_transport import DEFAULT_MODEL, make_transport, model_keywords
from core.utils.io import read_table, get_valid_rows
from core.utils.excel_io import write_xlsx_one_sheet
from core.methods.transform import m_n_shipping
from core.methods.lookup import apply_lookup
from core.methods.infer import infer_search_and_options
from core.methods.tree import apply_tree
from core.methods.retrieval import ReviewedMappings


# 비교 실험에서 상품 분류 입력 열 설정을 적용할 판매처별 작업 이름이다.
CATEGORY_JOBS = {"benepia": "표준카테고리", "bizmarket": "카테고리"}


# 분류표 파일 경로를 받아 원본 바이트의 SHA-256 값을 반환한다.
def catalog_sha256(path):
    # 1. 파일을 바이너리로 열어 내용 해시를 계산한다.
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


# 작업명을 받아 상품 분류 작업인지 참·거짓으로 반환한다.
def is_category_job(job):
    # 1. 정보고시 작업을 제외하고 분류 관련 이름을 확인한다.
    name = job.casefold()
    return "정보고시" not in name and ("카테고리" in name or "category" in name or "상품분류" in name)


# 분류표 파일명을 받아 판매처·입력 열 조합·작업·처리 방식 사전을 반환한다.
def parse_filename(fname):
    """
    New rule (preferred):
      {mall|COMMON}_{recipe}_{job}_{METHOD}.{csv|xlsx|xls}
      METHOD ∈ {LOOKUP,1TREE,2TREE,3TREE}  (case-insensitive)
    Legacy fallback:
      {recipe}_{METHOD}_{job}_{mall|COMMON}
    """
    # 1. 확장자를 뺀 이름에서 파일명 규칙을 해석한다.
    base = os.path.splitext(os.path.basename(fname))[0]
    # 판매처_입력열조합_작업명_처리방식 형식에서 네 정보를 추출한다.
    m = re.match(r"^(COMMON|[A-Za-z0-9]+)_(a|ad|i|[a-z]+)_(.+)_(LOOKUP|\d+TREE)$", base, re.IGNORECASE)

    if m:
        mall, recipe, job, method = m.groups()
        return {"mall": mall, "recipe": recipe, "job": job, "method": method.upper()}

    # legacy fallback
    # 2. 이전 파일명 순서도 읽되 원본 파일의 해석 규칙을 그대로 따른다.
    toks = base.split("_")
    if len(toks) >= 4:
        recipe = toks[0]
        method = toks[1].upper()
        job = "_".join(toks[2:-1]) or "작업"
        mall = toks[-1]
        return {"mall": mall, "recipe": recipe, "job": job, "method": method}

    return {"mall":"COMMON", "recipe":"a", "job":"작업", "method":"LOOKUP"}

# 입력 파일 경로를 받아 원본 행번호를 보존한 유효 상품 표를 반환한다.
def read_products(input_path):
    # 1. 파일을 읽고 상품 데이터 범위를 결정한다.
    data = get_valid_rows(read_table(input_path))
    # 2. A열이 빈 상품을 제외하면서 실제 엑셀 행번호를 함께 걸러 낸다.
    if not data.empty:
        first_col = data.iloc[:, 0]
        mask = first_col.notna() & first_col.astype(str).str.strip().ne("")
        source_rows = [row for row, keep in zip(data.attrs["source_rows"], mask) if keep]
        data = data.loc[mask].reset_index(drop=True)
        data.attrs["source_rows"] = source_rows
    # 3. 남은 상품이 없으면 실행 오류로 알린다.
    if data.empty:
        raise ValueError("입력 데이터가 비어있습니다.")
    return data


# 분류표 폴더와 판매처를 받아 작업·방식별 분류표 묶음을 반환한다.
def mapping_groups(mapping_dir, mall):
    # 1. 공통 폴더와 판매처 폴더의 분류표를 모은다.
    groups = {}
    for directory in [Path(mapping_dir) / "COMMON", Path(mapping_dir) / mall]:
        if not directory.is_dir():
            continue
        # 2. 표 형식 파일만 골라 같은 작업·방식의 파일을 묶는다.
        for path in sorted(directory.iterdir()):
            if path.suffix.lower() not in {".csv", ".xlsx", ".xls"}:
                continue
            meta = parse_filename(path)
            key = (meta["job"], meta["method"])
            groups.setdefault(key, []).append((meta, path))
    return groups


# 입력 상품·분류표·판매처·모델 설정을 받아 분류 결과 엑셀 경로 목록을 반환한다.
def run_batch(mapping_dir, input_path, malls, model_label, logger=print, progress_callback=None,
              *, model=DEFAULT_MODEL, mode="2way", transport=None, input_recipe=None, reviewed_csv=None):
    # 1. 실행 시각과 판매처별 저장 경로 목록을 준비한다.
    tstamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    out_paths = []

    # 현재값·전체값·상태를 받아 등록된 진행률 알림 함수에 전달한다.
    def _progress(current, total, status=None):
        # 1. 진행률 알림 함수가 있을 때만 호출한다.
        if progress_callback:
            progress_callback(current, total, status)

    # 2. 사용할 모델 호출 경로와 검토 완료 자료를 준비한다.
    transport = transport if transport is not None else make_transport(model)
    if input_recipe not in {None, "abd"}:
        raise ValueError("카테고리 입력은 매핑 레시피 또는 A+B+D 중 선택하세요.")
    reviewed = ReviewedMappings(reviewed_csv) if reviewed_csv else None
    verbose = os.getenv("VERBOSE_LOG", "1") == "1"
    logger(f"[RUN] model={model} mode={mode} mapping={mapping_dir} malls={malls} input={input_path}")
    _progress(0, 100, "초기화 중...")

    # ===== read input (사전 슬라이싱 제거) =====
    _progress(5, 100, "입력 파일 읽는 중...")
    # 3. 유효 상품 행을 읽고 원본 행번호를 보존한다.
    data = read_products(input_path)
    logger(f"[IO] rows={len(data)}")

    # ===== common INFER =====
    _progress(10, 100, "데이터 분석 중...")
    # 4. 옵션 유형을 추론한 뒤 상품명별 검색키워드를 만든다.
    infer_df = infer_search_and_options(data, transport=transport, logger=logger)
    logger(f"[INFER] infer_search_and_options done. cols={list(infer_df.columns)}")

    from core.methods.infer import normalize_name, tokenize

    name_norm = data.iloc[:, 0].astype(str).map(normalize_name)
    _progress(15, 100, "LLM 키워드 생성 중...")
    kw_llm_col = model_keywords(name_norm.tolist(), transport, tokenize, logger)
    infer_df = infer_df.copy()
    infer_df["검색키워드[LLM]"] = kw_llm_col

    # ===== common TRANSFORM =====
    _progress(35, 100, "데이터 변환 중...")
    # 5. 배송비·모델명·이미지 문자열을 공통 규칙으로 변환한다.
    trans_df, trans_red = m_n_shipping(data)
    logger(f"[TRANSFORM] done. cols={list(trans_df.columns)} red_marks={len(trans_red)}")

    # ===== per mall =====
    total_malls = len(malls)
    # 6. 판매처별로 분류표를 읽어 공통 결과와 결합한다.
    for mall_idx, mall in enumerate(malls):
        mall_progress_base = 40 + int((mall_idx / total_malls) * 55)
        _progress(mall_progress_base, 100, f"몰 처리 중: {mall} ({mall_idx + 1}/{total_malls})")
        logger(f"[MALL] start mall='{mall}'")

        groups = mapping_groups(mapping_dir, mall)
        orig_rows = data.attrs["source_rows"]
        traces = []

        # A열 원본 데이터 추출 (첫 번째 컬럼)
        try:
            original_col_a = data.iloc[:, 0].astype(str)
        except Exception:
            original_col_a = pd.Series([""]*len(data))

        # 원본 상품의 위치와 A열 값을 결과 표에 남겨 뒤의 양식 변환에서 다시 찾게 한다.
        res = pd.DataFrame({
            "원본행": orig_rows,
            "원본_A열": original_col_a.values,
            "상품명_정규화": infer_df.get("검색키워드[공통]", pd.Series([""]*len(data))).map(lambda s: s if s != "x" else "")
        })

        section_bounds = []
        before_cols = set(res.columns); res = res.join(infer_df)
        infer_new = [c for c in res.columns if c not in before_cols]
        if infer_new: section_bounds.append((infer_new[0], infer_new[-1], "INFER"))

        before_cols = set(res.columns); res = res.join(trans_df)
        trans_new = [c for c in res.columns if c not in before_cols]
        if trans_new: section_bounds.append((trans_new[0], trans_new[-1], "TRANSFORM"))

        all_red = list(trans_red)

        # 7. 같은 작업의 공통 분류표를 먼저 적용하고 판매처 분류표를 뒤에 적용한다.
        for (job, method), items in groups.items():
            items_sorted = sorted(items, key=lambda t: (t[0].get("mall","").upper() != "COMMON", os.path.basename(t[1])))
            block_cols_before = set(res.columns)

            out_df, last_red = None, []
            logger(f"[JOB] job='{job}' method='{method}' files={len(items_sorted)}")

            for meta, f in items_sorted:
                recipe = meta.get("recipe", "a")
                try:
                    mdf = read_table(f)
                except Exception as e:
                    logger(f"[ERROR] 매핑 읽기 실패: {f} -> {e}")
                    continue

                logger(f"[JOB] apply {os.path.basename(f)} | recipe={recipe}")
                # LOOKUP은 값 대조, TREE는 분류 경로 선택 함수로 연결한다.
                if method == "LOOKUP":
                    df2, r = apply_lookup(data, mdf, job_name=job, recipe=recipe)
                    out_df, last_red = df2, r
                elif method.endswith("TREE"):
                    depth = int(method.removesuffix("TREE"))
                    # 후보 비교 방식은 상품 분류 작업에 적용하고 정보고시 등은 두 경로 방식을 쓴다.
                    category_job = is_category_job(job)
                    is_experiment_category = job == CATEGORY_JOBS.get(mall.casefold())
                    job_mode = "2way" if mode == "retrieval" and not category_job else mode
                    df2, r = apply_tree(
                        data, mdf, job_name=job, recipe=recipe, depth=depth,
                        llm_model=model, transport=transport, mode=job_mode,
                        # A+B+D 입력 지정은 비교 대상 판매처의 상품 분류 작업에만 전달한다.
                        input_recipe=input_recipe if is_experiment_category else None,
                        mall=mall, catalog_sha256=catalog_sha256(f) if job_mode == "retrieval" else "",
                        reviewed=reviewed,
                        mapping_name=f"{f.parent.name}/{f.name}", trace_sink=traces.append,
                    )
                    # 8. 분류 실패와 검토 필요 상태를 선택 기록에서 집계한다.
                    errors = sum(trace["error"] is not None for trace in traces[-len(data):])
                    reviews = sum(trace["status"] == "review_required" for trace in traces[-len(data):])
                    if reviews:
                        logger(f"[REVIEW] {mall}/{job}: {reviews}/{len(data)} rows require review")
                    if errors:
                        logger(f"[ERROR] {mall}/{job}: {errors}/{len(data)} rows failed; see trace")
                    out_df, last_red = df2, r
                else:
                    logger(f"[WARN] Unknown METHOD: {method}")
                    continue

            # 9. 같은 작업의 기존 결과 열을 교체하고 확인할 셀을 합친다.
            if out_df is not None:
                job_prefix = f"{job}_"
                drop_cols = [c for c in res.columns if c == job or c.startswith(job_prefix)]
                if drop_cols:
                    logger(f"[JOB] drop existing columns for '{job}': {len(drop_cols)}")
                    res.drop(columns=drop_cols, inplace=True, errors="ignore")
                res = pd.concat([res, out_df], axis=1)
                all_red.extend([(i, c) for (i, c) in last_red])

                new_cols = [c for c in res.columns if c not in block_cols_before]
                if new_cols:
                    section_bounds.append((new_cols[0], new_cols[-1], method))
                    if verbose:
                        logger(f"[JOB] appended columns [{new_cols[0]}..{new_cols[-1]}]")

        # 10. 실행 시각과 판매처별 저장 폴더를 정한다.
        out_dir = os.path.join(os.path.dirname(input_path), "output", tstamp, mall)
        os.makedirs(out_dir, exist_ok=True)
        out_path = os.path.join(out_dir, f"{mall}_분류결과.xlsx")

        # 처리 종류에 따른 엑셀 헤더 색상이며 분류 점수에는 영향을 주지 않는다.
        section_styles = {
            "INFER": "#DDEEFF",
            "TRANSFORM": "#FFE5CC",
            "LOOKUP": "#E6F4EA",
            "1TREE": "#E8E1F7",
            "2TREE": "#E8E1F7",
            "3TREE": "#E8E1F7",
        }
        # 11. 결과 표·오류 표시·영역 경계를 엑셀 저장 함수에 전달한다.
        try:
            write_xlsx_one_sheet(
                out_path, res,
                red_marks=all_red,
                section_bounds=section_bounds,
                section_styles=section_styles,
                thick_border=True
            )
        except TypeError:
            write_xlsx_one_sheet(out_path, res, red_marks=all_red)

        # 12. AI 입력·선택 경로·오류가 담긴 추적 자료를 별도 JSONL로 저장한다.
        trace_path = Path(out_path).with_name(f"{mall}_classification.jsonl")
        with trace_path.open("x", encoding="utf-8") as trace_file:
            for trace in traces:
                trace_file.write(json.dumps(trace, ensure_ascii=False) + "\n")
        logger(f"[TRACE] {trace_path}")
        out_paths.append(out_path)
        logger(f"[SAVE] {out_path}")

    # 13. 완료를 알리고 생성한 엑셀 경로 목록을 반환한다.
    _progress(100, 100, "완료!")
    return out_paths

