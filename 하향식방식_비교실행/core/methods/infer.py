# 하향식 방식(그룹 2)의 상품명 정규화·검색키워드 생성·옵션 유형 추론을 담당한다.
# 상품 표의 D·E·J열과 모델 응답을 읽어 공통 검색 및 옵션 결과 표를 만든다.
# core/methods/infer.py
import pandas as pd
import re
import os
import json
import time
from typing import List

# 값을 받아 None·NaN을 빈 문자열로 바꾸고 나머지는 문자열로 반환한다.
def _to_str(x):
    # 1. 빈 값 여부를 구분한 뒤 문자열로 변환한다.
    if x is None: return ""
    if isinstance(x, float) and pd.isna(x): return ""
    return str(x)

# 상품 설명 문자열을 받아 앞 태그와 기호를 정리한 검색용 제목을 반환한다.
def normalize_title(d_text):
    # 1. 문자열의 태그·괄호·연속 공백을 정리한다.
    s = _to_str(d_text)
    # remove leading [....]
    # 앞쪽 대괄호 태그는 검색어에서 제외하고 허용 문자 외 기호는 공백으로 바꾼다.
    s = re.sub(r"^\s*\[[^\]]*\]\s*", "", s)
    s = re.sub(r"[\[\]\(\)\{\}]", " ", s)
    s = re.sub(r"[^0-9A-Za-z가-힣\-_/ ]", " ", s)
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s

# ===== 이름 정규화/토큰화/LLM 키워드 =====

# 검색에 도움이 적은 조사·단위·광고 표현을 제외하기 위한 낱말 집합이다.
_STOPWORDS = {
    "the","and","for","with","from","to","of","in","on","by","or",
    "ml","l","kg","g","mg","mm","cm","inch","in","oz","lb",
    "set","pack","box","new","best","free","sale",
    "정품","공식","무료","증정","사은품","행사","세트","대용량","소형","중형","대형"
}

# 상품명을 받아 구분자·괄호·공백·대소문자를 통일한 문자열을 반환한다.
def normalize_name(text: str) -> str:
    """
    대소문자/공백/특수문자 정리, 괄호·중복기호 정돈.
    - 맨 앞 [태그] 제거
    - 괄호류는 공백으로 치환
    - 중복 구분자/공백 축약
    - 소문자화
    """
    # 1. 상품명 앞 태그를 제거하고 기호 표기를 통일한다.
    s = _to_str(text)
    s = re.sub(r"^\s*\[[^\]]*\]\s*", "", s)         # leading [..]
    # 2. 괄호·목록 기호·슬래시·하이픈을 같은 표기로 정리한다.
    s = re.sub(r"[「」『』【】\[\]\(\)\{\}]", " ", s) # brackets -> space
    s = re.sub(r"[·•∙ㆍ]+", " ", s)                  # bullet-ish -> space
    s = re.sub(r"[\/\\\|]+", " / ", s)               # slashes normalized
    s = re.sub(r"[-_]+", "-", s)                     # hyphen runs
    s = re.sub(r"[^0-9A-Za-z가-힣\-\s/]", " ", s)     # strip others
    s = re.sub(r"\s+", " ", s).strip().lower()
    return s

# 상품명 문자열을 받아 불용어와 불필요한 한 글자를 제외한 낱말 목록을 반환한다.
def tokenize(text: str) -> List[str]:
    """
    한글/영문/숫자 토큰 분리. 자모/불용어/한 글자 토큰 최소 제거.
    """
    # 1. 정규화한 상품명을 한글·영문·숫자 낱말로 나눈다.
    s = normalize_name(text)
    # 한글·영문 소문자·숫자 이외의 문자를 낱말 구분자로 사용한다.
    toks = [t for t in re.split(r"[^0-9a-z가-힣]+", s) if t]
    # 한 글자 제거(숫자 제외), 불용어 제거
    out = []
    # 2. 숫자는 남기고 한 글자 낱말과 불용어는 제외한다.
    for t in toks:
        if t.isdigit():
            out.append(t)
            continue
        if len(t) <= 1:
            continue
        if t in _STOPWORDS:
            continue
        out.append(t)
    return out

# 키워드 목록과 최대 개수를 받아 정규화·중복 제거한 쉼표 구분 문자열을 반환한다.
def _dedup_keywords(keywords: List[str], max_k=5) -> str:
    # 1. 입력 순서대로 유효한 키워드를 모은다.
    seen, out = set(), []
    for k in keywords:
        k = normalize_name(k)
        if not k: continue
        if k in seen: continue
        seen.add(k)
        out.append(k)
        # 2. 지정한 개수에 도달하면 수집을 멈춘다.
        if len(out) >= max_k: break
    return ", ".join(out)

# ---------- LLM callers ----------
# GPT-5/O1 계열은 새로운 API 파라미터를 사용
# 모델 계열에 따라 요청의 출력 길이 인자 이름이 달라지는 경우를 구분한다.
_NEW_API_MODELS = ["gpt-5.1", "gpt-5-pro", "gpt-5", "gpt-5-mini", "gpt-5-nano", "o1", "o1-mini", "o1-preview"]

# 모델·프롬프트·대기 시간을 받아 OpenAI의 JSON 응답 본문 문자열을 반환한다.
def _llm_chat_complete_openai(model: str, prompt: str, timeout: int = 20) -> str:
    # 1. 환경변수 키와 모델별 출력 길이 설정으로 요청을 준비한다.
    import requests
    url = "https://api.openai.com/v1/chat/completions"
    headers = {
        "Authorization": f"Bearer {os.getenv('OPENAI_API_KEY','')}",
        "Content-Type": "application/json",
    }

    # GPT-5/O1 모델은 max_completion_tokens 사용
    # 2. 새 모델용 출력 길이 인자 또는 기존 인자를 골라 JSON 출력을 요청한다.
    if model in _NEW_API_MODELS:
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant that outputs strictly JSON."},
                {"role": "user", "content": prompt},
            ],
            "max_completion_tokens": 200,
            "response_format": {"type": "json_object"},  # JSON 강제
        }
    else:
        body = {
            "model": model,
            "messages": [
                {"role": "system", "content": "You are a helpful assistant that outputs strictly JSON."},
                {"role": "user", "content": prompt},
            ],
            "temperature": 0.2,
            "max_tokens": 200,
            "response_format": {"type": "json_object"},  # JSON 강제
        }

    # 3. 응답 상태를 확인하고 첫 답변의 본문을 반환한다.
    r = requests.post(url, headers=headers, json=body, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    return data["choices"][0]["message"]["content"]

# 모델·프롬프트·대기 시간을 받아 Gemini의 응답 본문 문자열을 반환한다.
def _llm_generate_gemini(model: str, prompt: str, timeout: int = 20) -> str:
    # 1. 환경변수 키를 읽어 프롬프트를 전송한다.
    import requests
    api_key = os.getenv("GEMINI_API_KEY","")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
    body = {"contents":[{"parts":[{"text": prompt}]}]}
    r = requests.post(url, json=body, timeout=timeout)
    r.raise_for_status()
    data = r.json()
    # Gemini returns candidates[0].content.parts[0].text
    return data["candidates"][0]["content"]["parts"][0]["text"]

# 모델명과 키의 존재 여부를 받아 사용할 제공사 이름을 반환한다.
def _detect_provider(model: str, openai_key: str, gemini_key: str) -> str:
    """
    모델 prefix로 제공사 라우팅:
    - 'gpt', 'o'로 시작 → openai
    - 'gem', 'gemini', 'google' 시작 → gemini
    - 미지정 → 키 있는 쪽 우선(openai > gemini), 없으면 'none'
    """
    # 1. 모델명 접두어를 먼저 확인하고 키 존재 여부를 보조 기준으로 쓴다.
    m = (model or "").strip().lower()
    if m.startswith(("gpt", "o")):
        return "openai"
    if m.startswith(("gem", "gemini", "google")):
        return "gemini"
    # 2. 모델명으로 결정하지 못한 경우 키가 있는 제공사를 선택한다.
    if openai_key:
        return "openai"
    if gemini_key:
        return "gemini"
    return "none"

# 정규화 상품명과 모델명을 받아 최대 다섯 검색키워드를 쉼표로 연결해 반환한다.
def query_search_keywords_llm(name_norm: str, model: str = "") -> str:
    """
    정규화 상품명 -> 5개 검색 키워드(JSON) 요청.
    - LLM_ENABLED != '1' 이면 빈 문자열 반환(상위에서 토큰 폴백).
    - 모델 prefix로 제공사 결정. 지정 제공사의 API 키가 없으면 즉시 예외를 던져 상위에서 경고/폴백.
    - 호출/파싱 실패 시 재시도 후 예외를 던져 상위에서 폴백.
    """
    # 1. AI 사용 여부와 비어 있는 상품명을 확인한다.
    if os.getenv("LLM_ENABLED","0") != "1":
        return ""

    name_norm = normalize_name(name_norm)
    if not name_norm:
        return ""

    # 2. 환경변수 키를 읽고 모델 제공사 및 기본 모델을 정한다.
    openai_key = os.getenv("OPENAI_API_KEY","").strip()
    gemini_key = os.getenv("GEMINI_API_KEY","").strip()

    provider = _detect_provider(model, openai_key, gemini_key)
    if provider == "none":
        # 의도적으로 실패를 올려서 상위에서 경고를 찍고 토큰 폴백하도록 함
        raise RuntimeError("LLM_NO_API_KEY")

    # 모델 기본값 보정
    if not model:
        model = "gpt-5.1" if provider == "openai" else "gemini-1.5-flash"

    # 지정 제공사인데 키가 없으면 즉시 예외
    if provider == "openai" and not openai_key:
        raise RuntimeError("LLM_NO_API_KEY_OPENAI")
    if provider == "gemini" and not gemini_key:
        raise RuntimeError("LLM_NO_API_KEY_GEMINI")

    # 3. 실제 상품명에서 다섯 검색키워드를 만들도록 요청문을 구성한다.
    prompt = (
        "다음 상품명을 온라인에서 검색할 때 적절한 핵심 키워드 5개를 JSON으로 반환하라.\n"
        "요구사항:\n"
        "1) 중복 금지, 2) 너무 일반적인 단어 제외(예: 무료, 행사, 정품 등), 3) 브랜드/모델/형태/용량 등 핵심만.\n"
        '반환형식: {"keywords": ["키워드1","키워드2","키워드3","키워드4","키워드5"]}\n\n'
        f"상품명: {name_norm}"
    )

    attempts = 3
    last_err = None
    last_txt = ""
    # 4. 모델을 호출하고 빈 답변·JSON 형식·키워드 목록 타입을 검사한다.
    for i in range(attempts):
        try:
            if provider == "openai":
                txt = _llm_chat_complete_openai(model, prompt, timeout=20)
            else:  # gemini
                txt = _llm_generate_gemini(model, prompt, timeout=20)

            last_txt = txt

            # 빈 응답 체크
            if not txt or not txt.strip():
                raise ValueError("EMPTY_RESPONSE")

            # JSON 파싱 (안전하게)
            try:
                m = re.search(r"\{.*\}", txt, re.S)
                if m:
                    js = json.loads(m.group(0))
                else:
                    js = json.loads(txt)
            except json.JSONDecodeError as je:
                raise ValueError(f"JSON parse failed: {je}, raw: {repr(txt[:300])}")

            kws = js.get("keywords", [])
            if not isinstance(kws, list):
                raise ValueError(f"Bad JSON format: 'keywords' is not list, got {type(kws)}")

            # 후처리: 토큰화 기반 정제 및 dedup
            # 5. 응답의 불용어·한 글자 표현·중복을 정리해 반환한다.
            cleaned = []
            for k in kws:
                t = normalize_name(k)
                if not t or t in _STOPWORDS:
                    continue
                if len(t) <= 1:
                    continue
                cleaned.append(t)
            return _dedup_keywords(cleaned, max_k=5)

        except Exception as e:
            last_err = e
            time.sleep(1.2 * (i + 1))
            continue

    # 모든 시도 실패 → 상위에서 경고/토큰 폴백하도록 예외
    raise RuntimeError(f"LLM_KW_FAILED: {last_err} | last_response: {repr(last_txt[:300])}")

# ---------- 신규: 옵션 묶음 유형 LLM ----------
# 옵션값 목록과 모델 호출 설정을 받아 옵션 유형 라벨 또는 빈 문자열을 반환한다.
def query_option_type_llm(options: List[str], model: str = "", *, transport=None, logger=None) -> str:
    """옵션 묶음을 설명하는 한 개의 모델 라벨을 반환한다."""
    # 1. 비어 있지 않은 옵션값을 정규화해 모은다.
    opts = [value for option in (options or []) if (value := normalize_name(option))]
    if not opts:
        return ""

    prompt = (
        "다음 옵션값 '묶음'이 대표적으로 어떤 유형인지 단 하나의 한국어 라벨로 판단하라.\n"
        "예: 색상, 사이즈, 용량, 수량, 재질, 패턴, 스타일, 모델, 호환기기, 길이, 폭, 높이, 규격, 혼합, 기타 등.\n"
        "목록에 없더라도 자연스러운 단일 라벨이면 됨. 값 자체 정규화는 하지 말 것.\n"
        '반드시 JSON만 출력: {"type":"라벨"}\n\n'
        f"옵션값 목록: {json.dumps(opts, ensure_ascii=False)}"
    )

    # 2. 호출 객체가 있으면 그 객체로 옵션 묶음 유형을 한 번 요청한다.
    if transport is not None:
        schema = {
            "type": "object", "additionalProperties": False, "required": ["type"],
            "properties": {"type": {"type": "string"}},
        }
        try:
            result, reported = transport(prompt, schema)
            # 3. 유형이 비어 있지 않은 문자열이고 모델 정보가 있는지 검사한다.
            label = result.get("type")
            if isinstance(label, str) and label.strip() and reported:
                return label.strip()
            raise ValueError("invalid option type response")
        except Exception as error:
            if logger:
                logger(f"[WARN] 옵션유형[LLM] 분류 실패: {error}")
            return ""

    # 4. 호출 객체가 없으면 환경변수로 기존 직접 호출 경로를 선택한다.
    if os.getenv("LLM_ENABLED", "0") != "1":
        return ""
    openai_key = os.getenv("OPENAI_API_KEY", "").strip()
    gemini_key = os.getenv("GEMINI_API_KEY", "").strip()
    provider = _detect_provider(model, openai_key, gemini_key)
    if (provider == "none" or (provider == "openai" and not openai_key)
            or (provider == "gemini" and not gemini_key)):
        return ""
    if not model:
        model = "gpt-5.1" if provider == "openai" else "gemini-1.5-flash"

    # 5. 직접 호출 경로에서만 최대 세 번 시도하고 실패하면 빈 유형을 남긴다.
    attempts = 3
    for i in range(attempts):
        try:
            txt = (_llm_chat_complete_openai(model, prompt, timeout=16)
                   if provider == "openai" else
                   _llm_generate_gemini(model, prompt, timeout=16))

            # 빈 응답 체크
            if not txt or not txt.strip():
                continue

            # JSON 파싱 (안전하게)
            try:
                m = re.search(r"\{.*\}", txt, re.S)
                if m:
                    js = json.loads(m.group(0))
                else:
                    js = json.loads(txt)
            except json.JSONDecodeError:
                continue

            label = _to_str(js.get("type", "")).strip()
            return label

        except Exception:
            time.sleep(0.8 * (i + 1))
            continue
    return ""

# 상품 표를 받아 공통 검색키워드·옵션 목록·개수·유형 표를 반환한다.
def infer_search_and_options(df, *, transport=None, logger=None):
    # 1. D·E·J열의 위치와 상품별 결과 목록을 준비한다.
    # 0부터 세는 표 위치에서 D=3, E=4, J=9이며 각 열의 의미를 고정해 읽는다.
    dcol = 3  # D
    ecol = 4  # E
    jcol = 9  # J

    search = []
    opt_raw = []
    opt_cnt = []
    opt_yesno = []
    opt_type_llm = []

    legacy_model = os.getenv("LLM_MODEL", "").strip() if transport is None else ""
    option_labels = {}

    # 2. 상품마다 D열 제목과 E열 값을 합쳐 공통 검색어를 만든다.
    for i in range(len(df)):
        d = normalize_title(df.iloc[i, dcol] if df.shape[1] > dcol else "")
        e = _to_str(df.iloc[i, ecol] if df.shape[1] > ecol else "")
        key = " ".join([t for t in [d, e] if t]).strip()
        if not key:
            key = "x"
        search.append(key)

        # options
        # 3. J열 옵션을 쉼표로 나누어 옵션 수와 유무를 계산한다.
        j = _to_str(df.iloc[i, jcol] if df.shape[1] > jcol else "")
        j = j.strip()
        if not j or j.lower() == "nan":
            opt_raw.append("x")
            opt_cnt.append(0)
            opt_yesno.append("X")
            opt_type_llm.append("")
        else:
            parts = [p.strip() for p in j.split(",") if p.strip()]
            opt_raw.append(", ".join(parts) if parts else "x")
            opt_cnt.append(len(parts))
            opt_yesno.append("O" if parts else "X")

            # 4. 같은 옵션값 묶음은 유형 추론 결과를 재사용한다.
            group = tuple(parts)
            if group and group not in option_labels:
                option_labels[group] = query_option_type_llm(
                    parts, model=legacy_model, transport=transport, logger=logger,
                )
            opt_type_llm.append(option_labels.get(group, ""))

    # 5. 각 상품 순서에 맞춰 검색·옵션 결과를 표로 반환한다.
    out_df = pd.DataFrame({
        "검색키워드[공통]": search,
        "옵션[공통]": opt_raw,
        "옵션개수[공통]": opt_cnt,
        "옵션유무[공통]": opt_yesno,
        "옵션유형[LLM]": opt_type_llm,   # ← 새 컬럼(실패/비활성 시 빈칸)
    })
    return out_df
