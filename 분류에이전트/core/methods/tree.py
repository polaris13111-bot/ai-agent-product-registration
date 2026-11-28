# 분류 에이전트의 상품 입력과 분류표를 경로 선택 알고리즘에 연결한다.
# 선택된 원본 분류표 행에서 분류명·분류코드를 꺼내 결과 표와 확인할 셀을 만든다.
# core/methods/tree.py
import pandas as pd
import re
import os
import json
import time
from core.methods.category_tree import CategoryTree, Task, classify
from core.methods.retrieval import Retrieval

# ───────────────────────── 공통 유틸 ─────────────────────────
# 값을 받아 None·NaN을 빈 문자열로 바꾸고 나머지는 문자열로 반환한다.
def _to_str(x):
    # 1. 빈 값 여부를 구분한 뒤 문자열로 변환한다.
    if x is None: return ""
    if isinstance(x, float) and pd.isna(x): return ""
    return str(x)

# 상품명 문자열을 받아 태그·기호·중복 공백을 정리한 소문자 문자열을 반환한다.
def _normalize_text(s):
    # 1. 입력을 문자열로 바꾼 뒤 앞쪽 태그와 기호를 정리한다.
    s = _to_str(s)
    # 맨 앞 대괄호 태그만 제거하고 나머지 괄호와 기호는 낱말 경계로 바꾼다.
    s = re.sub(r"^\s*\[[^\]]*\]\s*", "", s)
    s = re.sub(r"[\[\]\(\)\{\}]", " ", s)
    s = re.sub(r"[^0-9A-Za-z가-힣\-_/ ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s

# ───── [[숫자]] 폭 규칙 유틸 ─────
# 열 이름 끝 [[6]] 같은 표시는 분류코드를 여섯 자리로 맞추라는 뜻이다.
WIDTH_SUFFIX_RE = re.compile(r"\[\[(\d+)\]\]$")

# 열 이름의 [[숫자]] 표시를 읽어 기본 열 이름과 분류코드 자리수를 반환한다.
def _split_width_suffix(colname):
    """
    '분류코드[[6]]' -> ('분류코드', 6)
    '그냥컬럼'      -> ('그냥컬럼', None)
    """
    # 1. 열 끝의 자리수 표시를 찾는다.
    s = _to_str(colname)
    m = WIDTH_SUFFIX_RE.search(s)
    # 2. 자리수 표시가 있으면 기본 이름과 정수 자리수를 분리한다.
    if m:
        base = s[:m.start()]
        width = int(m.group(1))
        return base, width
    return s, None

# 값과 자리수를 받아 숫자 앞을 0으로 채운 문자열을 반환한다.
def _pad_with_zeros(value, width):
    """
    width가 6이면 '1388' → '001388' 만들어줌.
    width가 None 이거나 값이 비어있으면 그대로 반환.
    """
    # 1. 자리수 지정과 빈 값 여부를 먼저 확인한다.
    s = _to_str(value)
    if not width or s == "":
        return s
    # 숫자만 뽑아서 패딩 (섞여 있어도 숫자 부분만 사용)
    # 2. 숫자 외 글자를 제외하고 지정 자리수까지 앞을 0으로 채운다.
    digits = re.sub(r"\D", "", s)
    if digits == "":
        return s
    return digits.zfill(width)

# 상품 행과 입력 열 조합을 받아 지정 열들을 합친 정규화 상품명을 반환한다.
def _title_from_recipe(row, recipe):
    # recipe like "a" or "ad" or "a+j+o"  (A=0,B=1,...)
    # 1. 열 문자를 A=0 기준의 위치로 바꾼다.
    letters = recipe.lower().replace("+","")
    cols = []
    # 2. 지정 열을 순서대로 모으되 범위를 벗어난 열은 제외한다.
    for ch in letters:
        idx = ord(ch) - ord('a')
        if 0 <= idx < len(row):
            cols.append(_to_str(row.iloc[idx]))
    s = " ".join([_to_str(c) for c in cols if _to_str(c)])
    return _normalize_text(s)

# 처리 방식 이름을 받아 분류 깊이를 반환하며 해석되지 않으면 1을 쓴다.
def _depth_from_method(method: str) -> int:
    """METHOD가 1TREE|2TREE|3TREE이면 depth=1|2|3 추출."""
    # 1. 1TREE·2TREE·3TREE 형식에서 숫자를 추출한다.
    if not method: return 1
    # 앞 숫자는 허용된 분류 깊이이고 TREE는 경로 선택 처리 방식을 뜻한다.
    m = re.match(r"^([123])\s*tree$", str(method).strip(), re.IGNORECASE)
    return int(m.group(1)) if m else 1

# optional infer hooks (존재 시 사용)
try:
    from core.methods.infer import normalize_name as _norm_name
except Exception:
    _norm_name = _normalize_text
try:
    from core.methods.infer import tokenize as _tokenize
except Exception:
    _tokenize = lambda s: [t for t in re.split(r"[^0-9a-z가-힣]+", _normalize_text(s)) if t]

# ───── 로그 유틸 ─────
# 문자열과 길이 제한을 받아 로그용으로 줄인 문자열을 반환한다.
def _trim(s, n=300):
    # 1. 제한 길이를 넘으면 끝에 생략 표시를 붙인다.
    s = _to_str(s)
    return s if len(s) <= n else s[:n] + "...<trim>"

# ───── LLM 랭킹 래퍼 ─────
# 상품명·후보 목록·모델명을 받아 AI가 선택한 후보 위치를 반환한다.
def _rank_with_llm(product_name: str, candidates, model: str = "", logger=None, verbose=False) -> int:
    """
    후보 중 최적 1개 인덱스.
    LLM_ENABLED != '1' 이면 예외 → 상위에서 FALLBACK.
    상세 로그 출력(요청 시).
    """
    # 1. AI 사용 설정과 환경변수의 제공사 키를 확인한다.
    if os.getenv("LLM_ENABLED", "0") != "1":
        if logger and verbose:
            logger("[LLM] disabled by env -> raise for fallback")
        raise RuntimeError("LLM_DISABLED")

    # 2. 모델명 접두어와 키 존재 여부로 제공사를 결정한다.
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()

    # === 모델명 prefix로 제공사 라우팅 + 키 미설정 가드 (최소 수정) ===
    mlow = (model or "").strip().lower()
    if   mlow.startswith("gemini"):
        provider = "gemini"
        if not gemini_key:
            if logger: logger("[LLM] provider=gemini but GEMINI_API_KEY missing -> fallback")
            raise RuntimeError("LLM_NO_API_KEY")
    elif mlow.startswith("gpt"):
        provider = "openai"
        if not openai_key:
            if logger: logger("[LLM] provider=openai but OPENAI_API_KEY missing -> fallback")
            raise RuntimeError("LLM_NO_API_KEY")
    else:
        # 백업: 키 보유 여부로 선택
        if openai_key:
            provider = "openai"
        elif gemini_key:
            provider = "gemini"
        else:
            if logger: logger("[LLM] NO_API_KEY (no OpenAI/Gemini key) -> fallback")
            raise RuntimeError("LLM_NO_API_KEY")

    # 모델 기본값(미지정 시)
    if not model:
        model = "gpt-5.1" if provider == "openai" else "gemini-1.5-flash"
    # === 끝 ===

    # 3. 후보마다 0부터 번호를 붙여 하나의 위치만 고르도록 요청한다.
    cand_lines = "\n".join([f"{i}. {c}" for i, c in enumerate(candidates)])
    prompt = (
        "아래 상품명과 후보 목록 중 가장 알맞은 하나를 고르시오.\n"
        'JSON만: {"index": 0}\n\n'
        f"상품명: {product_name}\n후보:\n{cand_lines}\n"
    )

    if logger and verbose:
        logger(f"[LLM][REQ] provider={provider} model='{model}' cand={len(candidates)} name='{_trim(product_name, 150)}'")

    # 프롬프트와 모델명을 OpenAI에 보내 응답 본문 문자열을 반환한다.
    def _openai_call(prompt, model):
        # 1. 모델 계열에 맞는 JSON 요청을 준비한다.
        import requests
        url = "https://api.openai.com/v1/chat/completions"
        headers = {"Authorization": f"Bearer {openai_key}", "Content-Type": "application/json"}

        # GPT-5/O1 계열은 max_completion_tokens 사용
        # 새 출력 길이 인자를 쓰는 모델 목록이며 분류 점수 가중치와는 무관하다.
        _new_api_models = ["gpt-5.1", "gpt-5-pro", "gpt-5", "gpt-5-mini", "gpt-5-nano", "o1", "o1-mini", "o1-preview"]
        if model in _new_api_models:
            body = {
                "model": model,
                "messages": [{"role": "system", "content": "You output strictly JSON."},
                             {"role": "user", "content": prompt}],
                "max_completion_tokens": 100,
                "response_format": {"type": "json_object"},  # JSON 강제
            }
        else:
            body = {
                "model": model,
                "messages": [{"role": "system", "content": "You output strictly JSON."},
                             {"role": "user", "content": prompt}],
                "temperature": 0.0, "max_tokens": 100,
                "response_format": {"type": "json_object"},  # JSON 강제
            }

        # 2. HTTP 성공 여부를 확인하고 답변 텍스트만 꺼낸다.
        r = requests.post(url, headers=headers, json=body, timeout=20)
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    # 프롬프트와 모델명을 Gemini에 보내 응답 본문 문자열을 반환한다.
    def _gemini_call(prompt, model):
        # 1. 프롬프트를 요청 본문에 담고 응답 상태를 확인한다.
        import requests
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={gemini_key}"
        body = {"contents":[{"parts":[{"text": prompt}]}]}
        r = requests.post(url, json=body, timeout=20)
        r.raise_for_status()
        data = r.json()
        return data["candidates"][0]["content"]["parts"][0]["text"]

    # 4. 최대 세 번 호출하며 빈 응답·JSON 해석 실패·범위 밖 번호를 오류로 처리한다.
    attempts = 3
    last_txt = ""
    for i in range(attempts):
        try:
            txt = _openai_call(prompt, model) if provider == "openai" else _gemini_call(prompt, model)
            last_txt = txt

            # 빈 응답 체크
            if not txt or not txt.strip():
                if logger:
                    logger(f"[LLM][ERR] try={i+1} EMPTY_RESPONSE")
                raise ValueError("EMPTY_RESPONSE")

            # JSON 파싱 (안전하게)
            # 5. 답변에 설명이 섞인 경우 중괄호로 둘러싸인 JSON 부분을 먼저 해석한다.
            try:
                # 먼저 정규식으로 JSON 부분만 추출 시도
                m = re.search(r"\{.*\}", txt, re.S)
                if m:
                    js = json.loads(m.group(0))
                else:
                    # 정규식 실패하면 전체를 JSON으로 파싱 시도
                    js = json.loads(txt)
            except json.JSONDecodeError as je:
                if logger:
                    logger(f"[LLM][ERR] try={i+1} JSONDecodeError: {je}")
                    logger(f"[LLM][ERR] Raw response: {repr(txt[:500])}")
                raise

            # index 추출
            # 6. 후보 번호를 정수로 읽고 제시한 목록의 범위 안인지 확인한다.
            idx = int(js.get("index", -1))
            if logger and verbose:
                logger(f"[LLM][RES] try={i+1} text='{_trim(txt, 200)}' -> idx={idx}")

            # 유효성 검사
            if 0 <= idx < len(candidates):
                return idx

            if logger:
                logger(f"[LLM][ERR] try={i+1} BAD_INDEX: {idx} (범위: 0-{len(candidates)-1})")
            raise ValueError("BAD_INDEX")

        except Exception as e:
            if logger:
                # 에러 타입과 메시지 상세 로깅
                logger(f"[LLM][ERR] try={i+1} {type(e).__name__}: {_trim(str(e), 300)}")
                if last_txt and not isinstance(e, json.JSONDecodeError):
                    logger(f"[LLM][ERR] Last response: {repr(last_txt[:300])}")
            # 실패 시 대기 시간은 1초에서 시도마다 0.5초씩 늘어난다.
            time.sleep(1.0 + 0.5*i)
            continue

    # 모든 재시도 실패
    if logger:
        logger(f"[LLM][ERR] All {attempts} attempts failed. Last response: {repr(last_txt[:500])}")
    raise RuntimeError("LLM_RANK_FAILED")

# 문자열 목록을 받아 빈 값과 중복을 제외하되 순서는 유지한 목록을 반환한다.
def _unique_preserve(seq):
    # 1. 이미 본 값과 출력 목록을 따로 관리한다.
    seen = set()
    out = []
    for s in seq:
        if s not in seen and s != "":
            seen.add(s)
            out.append(s)
    return out

# 상품 낱말 집합과 후보 목록을 받아 겹치는 낱말이 많은 후보 위치를 반환한다.
def _pick_by_tokens(tok_set, candidates):
    # 단순 점수: 교집합 크기, 동률이면 더 긴 후보 우선
    # 1. 낱말 일치 개수를 비교하고 동점이면 긴 후보를 고른다.
    best_i, best_score, best_len = -1, -1, -1
    for i, c in enumerate(candidates):
        c_tokens = set(_tokenize(_to_str(c)))
        score = len(tok_set & c_tokens)
        if score > best_score or (score == best_score and len(c) > best_len):
            best_i, best_score, best_len = i, score, len(c)
    return best_i if best_i >= 0 else (0 if candidates else -1)

# ───────────────────────── 메인 로직 ─────────────────────────
# 상품 표와 분류표·작업 설정을 받아 분류 결과 표와 확인할 셀 목록을 반환한다.
def apply_tree(df, map_df, job_name, recipe, **kwargs):
    """
    매핑 포맷:
      - 1TREE: 1카테고리 필수, 키워드(선택), value*
      - 2TREE: 1카테고리,2카테고리 필수, 키워드(선택), value*
      - 3TREE: 1카테고리,2카테고리,3카테고리,키워드 필수, value*

    kwargs:
      depth, name_norm(pd.Series), tokens(pd.Series[List[str]]),
      llm_enabled(bool), llm_model(str), llm_cache(dict),
      hier_mode(bool=False), logger(callable|None), verbose(bool|env VERBOSE_LOG)
    """
    # 1. 분류 깊이·처리 방식·로그 설정을 읽는다.
    depth = kwargs.get("depth", 1)
    hier_mode = bool(kwargs.get("hier_mode", False))
    logger = kwargs.get("logger", None)
    verbose = bool(kwargs.get("verbose", os.getenv("VERBOSE_LOG", "1") == "1"))

    # 카테고리 열
    # 2. 분류 깊이에 해당하는 분류명 열과 부가 출력 열을 구분한다.
    all_cat_cols = [c for c in ["1카테고리","2카테고리","3카테고리","4카테고리","5카테고리","6카테고리"] if c in map_df.columns]
    cat_cols = all_cat_cols[:max(1, min(depth, len(all_cat_cols)))]

    key_col = "키워드" if "키워드" in map_df.columns else None
    extra_cols = [c for c in map_df.columns if c not in (([key_col] if key_col else []) + cat_cols)]

    # 3. 호출 객체가 제공되면 Task·classify를 쓰는 경로로 바로 연결한다.
    transport = kwargs.get("transport")
    if transport is not None:
        return _apply_model_tree(df, map_df, job_name, recipe, depth, cat_cols, extra_cols, transport, kwargs)

    # 폭 정보 저장: '분류코드[[6]]' 같은 컬럼 처리용
    # 4. 직접 처리 경로에서는 부가 열의 분류코드 자리수 규칙을 준비한다.
    extra_specs = {}  # 원래 이름 -> (출력용 이름, 자리수)
    for c in extra_cols:
        base, width = _split_width_suffix(c)
        extra_specs[c] = (base, width)

    # === 3TREE 키워드 결측 경고 ===
    if key_col and depth == 3:
        try:
            if map_df[key_col].isna().any() and logger:
                logger(f"[TREE] '{job_name}' 3TREE 키워드 결측 행 존재 -> 후보 확장 폴백")
        except Exception:
            pass
    # === 끝 ===

    # 입력명 정규화/토큰
    # 5. 주어진 정규화 이름과 낱말을 재사용하거나 입력 표에서 생성한다.
    if "name_norm" in kwargs and kwargs["name_norm"] is not None:
        name_norm = kwargs["name_norm"]
    else:
        first_col = df.columns[0]
        name_norm = df[first_col].astype(str).map(_norm_name)

    if "tokens" in kwargs and kwargs["tokens"] is not None:
        tokens = kwargs["tokens"]
    else:
        tokens = name_norm.map(_tokenize)

    llm_enabled = bool(kwargs.get("llm_enabled", False))
    llm_model   = _to_str(kwargs.get("llm_model", ""))
    llm_cache   = kwargs.get("llm_cache", {})

    if logger:
        logger(f"[TREE] job='{job_name}' depth={depth} hier_mode={hier_mode} "
               f"cats={cat_cols} key_col={'Y' if key_col else 'N'} rules={len(map_df)} rows={len(df)} "
               f"LLM_ENABLED={llm_enabled} model='{llm_model}'")

    # extras 매핑 (원래 컬럼 이름 기준)
    # 6. 부가 값과 상품별 선택 경로·전략·사유를 담을 결과 목록을 준비한다.
    extras = {c: list(map_df[c]) for c in extra_cols}

    # 출력 준비
    sel_path = []
    out_cols = {f"{job_name}_{c}": [] for c in cat_cols}
    # 폭 규칙 적용: [[6]] 등 떼고 출력용 이름으로 버킷 생성
    extra_out = {}
    for c in extra_cols:
        base, width = extra_specs[c]
        extra_out[f"{job_name}_{base}"] = []
    out_strategy, out_candidates, out_reason = [], [], []
    red = []

    # ─────────── 기존 단일랭킹 모드 ───────────
    # 7. 단일 순위 방식은 키워드로 후보 행을 추린 뒤 한 번에 비교한다.
    if not hier_mode:
        if logger and verbose:
            logger(f"[TREE][LEGACY] start single-pass ranking mode")

        # 키워드 행기반 후보 생성
        kw_rows = []
        if key_col:
            for i in range(len(map_df)):
                kw_str = _to_str(map_df[key_col].iloc[i]).strip()
                kw_rows.append(set(_tokenize(kw_str)) if kw_str else set())
        else:
            kw_rows = [set() for _ in range(len(map_df))]

        # 상품 낱말과 후보 행 위치를 받아 키워드·분류명 일치 점수가 가장 높은 행을 반환한다.
        def _heuristic_pick(tok_set, cand_idx_list):
            # 1. 후보별 낱말 일치 점수를 계산한다.
            # 키워드 일치는 1점, 분류명 낱말 일치는 0.5점으로 합산한다.
            best_j, best_score = -1, -1
            for j in cand_idx_list:
                kwset = kw_rows[j]
                score = len(tok_set & kwset)
                cat_join = " ".join([_to_str(map_df[c].iloc[j]) for c in cat_cols])
                score += len(tok_set & set(_tokenize(cat_join))) * 0.5
                if score > best_score:
                    best_score, best_j = score, j
            return best_j if best_j >= 0 else (cand_idx_list[0] if cand_idx_list else -1)

        # 8. 상품마다 낱말과 분류표 키워드의 일치 여부로 후보를 모은다.
        for i in range(len(df)):
            tok_set = set(tokens.iloc[i]) if hasattr(tokens, "iloc") else set(tokens[i])
            if logger and verbose:
                logger(f"[TREE][row={i}] tokens={list(tok_set)[:12]}")

            cands = []
            if key_col is None:
                cands = list(range(len(map_df)))
            else:
                for j in range(len(map_df)):
                    if not kw_rows[j] or (tok_set & kw_rows[j]):
                        cands.append(j)

            pick_idx = -1
            strategy = "FALLBACK"
            reason = ""

            # 9. AI 선택을 사용할 수 없거나 응답이 잘못되면 낱말 일치 점수를 사용한다.
            if cands:
                if llm_enabled:
                    try:
                        nn = _to_str(name_norm.iloc[i]) if hasattr(name_norm, "iloc") else _to_str(name_norm[i])
                        # 같은 상품·작업·후보 조건의 선택 결과는 메모리에 보관해 재사용한다.
                        cache_key = (nn, job_name, f"{len(cat_cols)}TREE", tuple(cands)[:20])
                        if cache_key in llm_cache:
                            pick_idx = llm_cache[cache_key]
                            strategy = "LLM"
                            if logger and verbose:
                                logger(f"[TREE][row={i}] LLM cache hit -> idx={pick_idx}")
                        else:
                            cand_paths = []
                            for j in cands:
                                cats = [_to_str(map_df[c].iloc[j]) for c in cat_cols]
                                cand_paths.append(" ".join([v for v in cats if v]))
                            if logger and verbose:
                                logger(f"[TREE][row={i}] LLM rank among {len(cand_paths)} candidates")
                            pos = _rank_with_llm(nn, cand_paths, model=llm_model, logger=logger, verbose=verbose)
                            if isinstance(pos, int) and 0 <= pos < len(cands):
                                pick_idx = cands[pos]; llm_cache[cache_key] = pick_idx; strategy = "LLM"
                            else:
                                pick_idx = _heuristic_pick(tok_set, cands); reason = "LLM_BAD_RESPONSE"
                    except Exception as e:
                        if logger:
                            logger(f"[TREE][row={i}] LLM_ERROR -> fallback ({type(e).__name__})")
                        pick_idx = _heuristic_pick(tok_set, cands); reason = "LLM_ERROR"
                else:
                    pick_idx = _heuristic_pick(tok_set, cands)
            # 후보가 없을 때의 원본 기본 선택 규칙과 확인 표시를 적용한다.
            else:
                pick_idx = 0 if len(map_df) > 0 else -1
                reason = "NO_CANDIDATE"
                if pick_idx == -1:
                    out_candidates.append(0); out_strategy.append(strategy); out_reason.append("NO_RULE")
                    sel_path.append("")
                    for c in cat_cols: out_cols[f"{job_name}_{c}"].append("")
                    for c in extra_cols:
                        base, width = extra_specs[c]
                        extra_out[f"{job_name}_{base}"].append("")
                    if cat_cols: red.append((i, f"{job_name}_{cat_cols[0]}"))
                    if logger and verbose:
                        logger(f"[TREE][row={i}] NO_RULE")
                    continue

            # 10. 선택 행의 분류명·분류코드를 출력 열에 기록한다.
            cats = [_to_str(map_df[c].iloc[pick_idx]) for c in cat_cols]
            for c, v in zip(cat_cols, cats): out_cols[f"{job_name}_{c}"].append(v)
            path = " > ".join([v for v in cats if v]); sel_path.append(path)

            # extra 컬럼: [[n]] 규칙 적용
            for c in extra_cols:
                base, width = extra_specs[c]
                raw = extras[c][pick_idx]
                val = _pad_with_zeros(raw, width)
                extra_out[f"{job_name}_{base}"].append(val)

            out_candidates.append(len(cands))
            out_strategy.append("LLM" if reason == "" and llm_enabled else "FALLBACK")
            out_reason.append(reason)
            # 미매칭·모델 오류·잘못된 응답은 엑셀에서 확인할 셀로 표시한다.
            if reason in ("NO_CANDIDATE", "LLM_ERROR", "LLM_BAD_RESPONSE") and cat_cols:
                red.append((i, f"{job_name}_{cat_cols[0]}"))

            if logger and verbose:
                logger(f"[TREE][row={i}] strategy={out_strategy[-1]} cand={len(cands)} path='{path}' reason='{reason}'")

        # 11. 선택 근거와 부가 값을 표로 묶는다.
        out_df = pd.DataFrame({
            f"{job_name}_선택전략": out_strategy,
            f"{job_name}_후보수": out_candidates,
            f"{job_name}_미매칭사유": out_reason,
            f"{job_name}_선택경로": sel_path
        })
        for c in cat_cols: out_df[f"{job_name}_{c}"] = out_cols[f"{job_name}_{c}"]
        for c in extra_cols:
            base, width = extra_specs[c]
            colname = f"{job_name}_{base}"
            out_df[colname] = extra_out[colname]

        # 멀티라인 분할
        # 12. 한 셀의 여러 줄 분류코드는 번호가 붙은 별도 열로 펼친다.
        for c in list(out_df.columns):
            if c.endswith("분류코드"):
                parts = out_df[c].astype(str).str.split(r"[\r\n]+")
                maxn = parts.map(lambda x: len(x) if isinstance(x, list) else 0).max()
                if maxn and maxn > 1:
                    for k in range(maxn):
                        out_df[f"{c}_{k+1}"] = parts.map(
                            lambda arr: (arr[k].strip() if k < len(arr) else "") if isinstance(arr, list) else ""
                        )
        return out_df, red

    # ─────────── 단계별(hier_mode=True) ───────────
    if logger and verbose:
        logger("[TREE][HIER] start hierarchical selection mode")

    # 13. 단계별 방식은 상품마다 전체 분류표에서 시작해 하위 범위를 좁힌다.
    for i in range(len(df)):
        nn = _to_str(name_norm.iloc[i]) if hasattr(name_norm, "iloc") else _to_str(name_norm[i])
        tok_set = set(tokens.iloc[i]) if hasattr(tokens, "iloc") else set(tokens[i])

        sub = map_df.copy()
        used_llm = False
        reason = ""
        last_candidates = 0

        if logger and verbose:
            logger(f"[TREE][row={i}] name='{_trim(nn,150)}' tokens={list(tok_set)[:12]}")

        # 14. 현재 분류 단계에서 선택할 수 있는 이름을 중복 없이 모은다.
        for level, c in enumerate(cat_cols, start=1):
            cand_vals = _unique_preserve([_to_str(v) for v in sub[c].tolist()])
            cand_vals = [v for v in cand_vals if v]  # 빈값 제거
            last_candidates = len(cand_vals)

            if logger and verbose:
                logger(f"[TREE][row={i}][L{level}] candidates({len(cand_vals)}): {cand_vals[:30]}")

            if not cand_vals:
                reason = f"NO_CANDIDATE_L{level}"
                break

            # LLM or Fallback
            # 15. AI 또는 낱말 점수로 하나를 선택하고 잘못된 위치는 기본 위치로 보정한다.
            try:
                if llm_enabled:
                    cache_key = ("HIER", level, nn, job_name, tuple(cand_vals))
                    if cache_key in llm_cache:
                        pick = llm_cache[cache_key]; used_llm = True
                        if logger and verbose:
                            logger(f"[TREE][row={i}][L{level}] cache_hit idx={pick}")
                    else:
                        pos = _rank_with_llm(nn, cand_vals, model=llm_model, logger=logger, verbose=verbose)
                        pick = pos if isinstance(pos, int) else _pick_by_tokens(tok_set, cand_vals)
                        llm_cache[cache_key] = pick; used_llm = True
                else:
                    pick = _pick_by_tokens(tok_set, cand_vals)
            except Exception as e:
                pick = _pick_by_tokens(tok_set, cand_vals)
                if reason == "": reason = f"LLM_ERROR_L{level}"
                if logger:
                    logger(f"[TREE][row={i}][L{level}] LLM_ERROR -> fallback ({type(e).__name__})")

            if pick is None or pick < 0 or pick >= len(cand_vals):
                pick = 0
                if reason == "": reason = f"BAD_PICK_L{level}"

            chosen = cand_vals[pick]
            if logger and verbose:
                logger(f"[TREE][row={i}][L{level}] choose='{chosen}' idx={pick}")

            # 하위 필터링
            # 16. 고른 분류명에 해당하는 행만 남겨 다음 단계에 전달한다.
            sub = sub[sub[c] == chosen]
            if sub.empty:
                reason = f"EMPTY_AFTER_L{level}"
                break

        # 최종 행 선택
        # 17. 마지막까지 남은 행에서 출력값을 읽으며 비어 있으면 원본 대체 규칙을 따른다.
        if not sub.empty:
            pick_row = sub.index[0]
        else:
            pick_row = map_df.index[0] if len(map_df) else -1
            if reason == "": reason = "NO_RULE"

        # 결과 누적
        cats = []
        # 18. 선택 경로와 부가 열을 쌓고 실패 사유가 있으면 표시한다.
        for idx, c in enumerate(cat_cols):
            val = _to_str(map_df.loc[pick_row, c]) if pick_row != -1 and c in map_df.columns else ""
            cats.append(val)
            out_cols[f"{job_name}_{c}"].append(val)

        path = " > ".join([v for v in cats if v])
        sel_path.append(path)

        # extra 컬럼: [[n]] 규칙 적용
        for c in extra_cols:
            base, width = extra_specs[c]
            raw = map_df.loc[pick_row, c] if pick_row != -1 else ""
            val = _pad_with_zeros(raw, width)
            extra_out[f"{job_name}_{base}"].append(val)

        out_candidates.append(last_candidates)
        out_strategy.append("LLM" if used_llm else "FALLBACK")
        out_reason.append(reason)

        if logger and verbose:
            logger(f"[TREE][row={i}] strategy={out_strategy[-1]} cand={last_candidates} path='{path}' reason='{reason}'")

        if reason and cat_cols:
            red.append((i, f"{job_name}_{cat_cols[0]}"))

    # 19. 상품별 결과를 표로 만든 뒤 여러 줄 분류코드를 나누어 반환한다.
    out_df = pd.DataFrame({
        f"{job_name}_선택전략": out_strategy,
        f"{job_name}_후보수": out_candidates,
        f"{job_name}_미매칭사유": out_reason,
        f"{job_name}_선택경로": sel_path
    })
    for c in cat_cols:
        out_df[f"{job_name}_{c}"] = out_cols[f"{job_name}_{c}"]
    for c in extra_cols:
        base, width = extra_specs[c]
        colname = f"{job_name}_{base}"
        out_df[colname] = extra_out[colname]

    # 멀티라인 분할
    for c in list(out_df.columns):
        if c.endswith("분류코드"):
            parts = out_df[c].astype(str).str.split(r"[\r\n]+")
            maxn = parts.map(lambda x: len(x) if isinstance(x, list) else 0).max()
            if maxn and maxn > 1:
                for k in range(maxn):
                    out_df[f"{c}_{k+1}"] = parts.map(
                        lambda arr: (arr[k].strip() if k < len(arr) else "") if isinstance(arr, list) else ""
                    )

    return out_df, red


# 상품 표·분류표·모델 호출 설정을 받아 선택 기록에 근거한 결과 표와 표시 셀을 반환한다.
def _apply_model_tree(df, mapping, job, recipe, depth, cat_cols, extra_cols, transport, options):
    # 1. 분류표의 분류명 열을 경로 자료로 바꾼다.
    rows = (tuple(_to_str(value).strip() for value in row)
            for row in mapping[cat_cols].itertuples(index=False, name=None))
    # 2. 후보 비교 방식에는 분류코드·분류표 해시·검토 자료를 함께 전달한다.
    if options["mode"] == "retrieval":
        code_column = next((col for name in ("분류코드", "카테고리코드", "표준카테고리", "카테고리")
                            for col in extra_cols if _split_width_suffix(col)[0] == name), None)
        if code_column is None:
            codes = [""] * len(mapping)
        else:
            _, width = _split_width_suffix(code_column)
            codes = [_pad_with_zeros(value, width) for value in mapping[code_column]]
        tree = Retrieval(rows, depth, codes, mall=options.get("mall", ""),
                         digest=options.get("catalog_sha256", ""), reviewed=options.get("reviewed"))
    else:
        tree = CategoryTree(rows, depth)
    source_rows = df.attrs.get("source_rows", range(1, len(df) + 1))
    override = options.get("input_recipe")
    if override is not None:
        # 입력 열 조합은 중복 없는 영문 소문자이며 실제 상품 표에 해당 열이 있어야 한다.
        if not re.fullmatch(r"[a-z]+", override) or len(set(override)) != len(override):
            raise ValueError(f"잘못된 분류 입력 열 레시피: {override}")
        missing = [letter.upper() for letter in override if ord(letter) - ord("a") >= df.shape[1]]
        if missing:
            raise ValueError(f"분류 입력에 필요한 열이 없습니다: {', '.join(missing)}")

    # 상품 한 행을 받아 지정된 입력 열 조합에 따른 AI 입력 문자열을 반환한다.
    def effective_input(row):
        # 1. 별도 입력 열 설정이 없으면 분류표의 열 조합을 사용한다.
        if override is None:
            return _title_from_recipe(row, recipe)
        return "\n".join(_norm_name(row.iloc[ord(letter) - ord("a")]) for letter in override)

    # 3. 원본 행번호와 실제 AI 입력을 Task에 담아 묶음 분류에 전달한다.
    tasks = [
        Task(source_row, effective_input(row), tree, options["mode"],
             options["llm_model"], options["mapping_name"])
        for source_row, (_, row) in zip(source_rows, df.iterrows())
    ]
    traces = classify(tasks, transport, options.get("batch_size", 12))
    output = []
    red = []
    # 4. 선택 기록의 분류표 행번호를 기준으로 결과를 복원한다.
    for index, trace in enumerate(traces):
        trace["recipe"] = recipe
        trace["input_excel_columns"] = list((override or recipe).upper())
        trace["effective_input"] = trace["product"]
        trace["status"] = ("error" if trace["error"] else
                           "review_required" if trace.get("review_reason") else "classified")
        position = trace["mapping_row"]
        step = trace["decisions"][-1] if trace["decisions"] else {}
        record = {
            f"{job}_선택전략": (
                "ERROR" if trace["error"] else "REVIEW_REQUIRED" if trace.get("review_reason") else
                "HUMAN_REVIEWED" if trace.get("reviewed_reuse") else "LLM" if trace["model_reported"] else "RULE"
            ),
            f"{job}_후보수": step.get("option_count", 0),
            f"{job}_미매칭사유": trace["error"] or trace.get("review_reason") or "",
            f"{job}_선택경로": " > ".join(trace["selected_path"] or []),
        }
        if trace["status"] != "classified" and cat_cols:
            red.append((index, f"{job}_{cat_cols[0]}"))
        # 5. AI가 새 분류코드를 만드는 대신 원본 분류표의 선택 행 값을 복사한다.
        for col in cat_cols:
            record[f"{job}_{col}"] = _to_str(mapping.iloc[position][col]) if position is not None else ""
        for col in extra_cols:
            base, width = _split_width_suffix(col)
            value = mapping.iloc[position][col] if position is not None else ""
            record[f"{job}_{base}"] = _pad_with_zeros(value, width)
        trace["outputs"] = {key: value for key, value in record.items() if key.endswith(
            tuple(f"_{_split_width_suffix(col)[0]}" for col in extra_cols)
        )}
        output.append(record)
    result = pd.DataFrame(output, index=df.index)
    # 6. 분류코드 열을 나누고 등록된 기록 수신 함수에 상품별 기록을 전달한다.
    _split_codes(result)
    sink = options.get("trace_sink")
    if sink is not None:
        for trace in traces:
            sink(trace)
    return result, red


# 결과 표의 여러 줄 분류코드를 읽어 번호가 붙은 별도 열로 추가한다.
def _split_codes(output):
    # 1. 분류코드 열을 찾아 줄바꿈 단위로 나눈다.
    for col in output.columns.tolist():
        if col.endswith("분류코드"):
            parts = output[col].astype(str).str.split(r"[\r\n]+")
            if parts.empty:
                continue
            count = parts.map(len).max()
            if count > 1:
                for index in range(count):
                    output[f"{col}_{index + 1}"] = parts.map(
                        lambda values: values[index].strip() if index < len(values) else ""
                    )
