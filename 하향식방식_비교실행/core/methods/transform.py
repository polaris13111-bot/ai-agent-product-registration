# 하향식 방식(그룹 2)의 공통 값 변환 규칙을 모은다.
# 배송비·모델명·이미지 셀을 읽어 양식 변환 모듈에서 사용할 가공 열과 오류 표시를 만든다.
# core/methods/transform.py
import pandas as pd
import re
import html  # HTML 엔티티 복원용

# 엑셀 저장부에서 공통 변환 결과의 영역을 구분할 때 쓰는 이름이다.
SECTION_LABEL = "TRANSFORM"
# 변환 결과 영역의 이름을 문자열로 반환한다.
def get_section_label():
    # 1. 엑셀 영역 구분에 사용할 상수를 돌려준다.
    return SECTION_LABEL

# 값을 받아 None·NaN을 빈 문자열로 바꾸고 나머지는 문자열로 반환한다.
def _to_str(x):
    # 1. 빈 값 여부를 구분한 뒤 문자열로 변환한다.
    if x is None: return ""
    if isinstance(x, float) and pd.isna(x): return ""
    return str(x)

# 배송비 값을 받아 단위·쉼표를 제외한 정수 또는 None을 반환한다.
def _parse_num(x):
    # 1. 숫자·소수점·부호 외의 글자를 정리한다.
    s = _to_str(x).replace(",", "").strip()
    if s == "" or s.lower() == "nan": return None
    # 쉼표·통화 단위는 제외하고 소수점과 음수 부호는 숫자 해석에 남긴다.
    s = re.sub(r"[^0-9.\-]", "", s)
    if s == "" or s == ".": return None
    # 2. 숫자로 읽을 수 있으면 소수 부분을 버려 정수로 반환한다.
    try:
        return int(float(s))
    except:
        return None

# 모델명을 받아 한글·영문·숫자만 남긴 문자열을 반환한다.
def _clean_model_e(s):
    """E열(모델명) 특수문자+공백 제거: 한글/영문/숫자만 연속으로 남김."""
    # 1. 공백과 특수기호를 제거한다.
    s = _to_str(s)
    # 모델명에서는 한글·영문·숫자 외의 글자를 모두 제거한다.
    s = re.sub(r"[^0-9A-Za-z가-힣]+", "", s)
    return s

# ===== R열 이미지 처리: s1을 기준으로, s2/s3... 있으면 같은 경로로 추가 =====

# 셀 문자열에서 첫 JPG·JPEG 주소를 찾아 문자열로 반환한다.
def _extract_first_http_image(text: str):
    """
    문자열에서 첫 번째 http~ ('.jpg' 또는 '.jpeg')까지를 반환.
    대소문자 무시, HTML 엔티티 복원.
    없으면 "" 반환.
    """
    # 1. HTML 문자 표기를 복원하고 http 시작 위치를 찾는다.
    s = html.unescape(_to_str(text))
    lower = s.lower()
    i = lower.find("http")
    if i == -1:
        return ""
    # 2. 첫 HTTP 주소 뒤에서 가장 가까운 JPG 또는 JPEG 확장자까지 선택한다.
    j1 = lower.find(".jpg", i)
    j2 = lower.find(".jpeg", i)
    if j1 == -1 and j2 == -1:
        return ""
    # 가장 가까운 확장자 선택
    cand = [p for p in (j1, j2) if p != -1]
    j = min(cand)
    ext_len = 4 if lower[j:j+4] == ".jpg" else 5
    return s[i:j+ext_len].strip()

# s1.jpg·s2.jpeg처럼 이미지 번호와 확장자를 구분해 찾는다.
_sn_re = re.compile(r's(\d+)\.(jpe?g)', re.IGNORECASE)

# 이미지 셀 문자열을 받아 첫 이미지 경로를 기준으로 번호별 주소 목록을 반환한다.
def _build_series_from_s1(cell_text: str):
    """
    규칙:
      - s1 URL 하나 추출.
      - 같은 셀 텍스트에 s2.jpg, s3.jpg ... 가 '문자열로' 존재하면,
        s1의 폴더 경로/확장자를 기준으로 풀 URL을 만들어 순서대로 추가.
      - 중복 방지.
    반환: [url_s1, url_s2, url_s3, ...]
    """
    # 1. 첫 이미지 주소가 없으면 빈 목록을 반환한다.
    s = html.unescape(_to_str(cell_text))
    s1 = _extract_first_http_image(s)
    if not s1:
        return []

    # s1의 베이스 경로와 확장자 추출
    # 2. 첫 이미지에서 공통 폴더와 확장자 위치를 알아낸다.
    slash = s1.rfind("/")
    base = s1[:slash+1] if slash != -1 else s1  # .../ 까지
    # s1의 확장자(대소문자 보존)
    dot = s1.rfind(".")
    ext = s1[dot:] if dot != -1 else ".jpg"

    out = []
    seen = set()

    # 1) s1 먼저
    # 3. 첫 이미지를 먼저 넣고 같은 셀에 나타난 후속 번호를 순서대로 추가한다.
    url = s1
    if url not in seen:
        seen.add(url)
        out.append(url)

    # 2) 셀에 등장하는 sN(.jpg|.jpeg) 찾아서(등장 순서 유지), N>=2만 추가
    for m in _sn_re.finditer(s):
        n = int(m.group(1))
        ext_found = "." + m.group(2)  # .jpg / .jpeg (소문자)
        if n <= 1:
            continue
        # 경로는 s1과 동일, 파일명만 sN으로 바꿔서 생성
        # 확장자는 '등장한 그대로' 사용 (원하면 s1의 ext로 통일하려면 ext 사용)
        # 후속 이미지 주소의 폴더는 첫 이미지와 같고 번호 및 확장자는 셀 표기를 따른다.
        new_url = f"{base}s{n}{ext_found}"
        if new_url not in seen:
            seen.add(new_url)
            out.append(new_url)

    return out

# 이미지 주소 목록을 받아 각 주소를 하트 구분자로 감싼 여러 줄 문자열을 반환한다.
def _urls_to_hearts(urls):
    """각 URL을 ♥URL♥로 감싸 개행으로 연결."""
    # 1. 빈 목록은 빈 문자열로 처리한다.
    if not urls:
        return ""
    return "\n".join([f"♥{u}♥" for u in urls])

# 상품 표를 받아 배송비·모델명·이미지를 가공한 표와 확인할 셀 목록을 반환한다.
def m_n_shipping(df):
    # M: 왕복배송비, N: 제주도선료, E: 모델명, R: 이미지
    # 1. M·N·E·R열의 값을 행 순서대로 준비한다.
    mcol = 12  # M
    ncol = 13  # N
    ecol = 4   # E(모델명)
    rcol = 17  # R(이미지) (A=0 기준)

    # 2. 없는 입력 열은 상품 수와 같은 길이의 빈 값으로 준비한다.
    M = df.iloc[:, mcol] if df.shape[1] > mcol else pd.Series([""]*len(df))
    N = df.iloc[:, ncol] if df.shape[1] > ncol else pd.Series([""]*len(df))
    E = df.iloc[:, ecol] if df.shape[1] > ecol else pd.Series([""]*len(df))
    R = df.iloc[:, rcol] if df.shape[1] > rcol else pd.Series([""]*len(df))

    m_std, n_std, summary, e_clean, r_hearts = [], [], [], [], []
    red = []
    # 3. 배송비를 정수로 읽고 값이 없으면 배송 요약 셀을 확인 대상으로 표시한다.
    for i in range(len(df)):
        m = _parse_num(M.iloc[i])
        n = _parse_num(N.iloc[i])
        m_std.append("" if m is None else m)
        n_std.append("" if n is None else n)
        if m is None or n is None:
            summary.append("x")
            red.append((i, "가공_배송요약"))
        else:
            # 왕복배송비와 제주도선료를 ^로 연결해 조회형 분류표의 검색 키로 쓴다.
            summary.append(f"{m}^{n}")

        # 모델명 클린
        # 4. 모델명 기호를 지우고 이미지 주소 목록을 하트 구분 형식으로 만든다.
        e_clean.append(_clean_model_e(E.iloc[i]))

        # R열: s1 기준 + s2/s3… 존재 시 같은 경로로 추가 → ♥URL♥
        urls = _build_series_from_s1(R.iloc[i])
        r_hearts.append(_urls_to_hearts(urls))

    # 5. 가공 열과 오류 표시를 행 순서대로 반환한다.
    out_df = pd.DataFrame({
        "가공_왕복배송비_std": m_std,
        "가공_제주도선료_std": n_std,
        "가공_배송요약": summary,
        "가공_E모델_무특수": e_clean,
        "가공_R이미지_하트": r_hearts,   # 신규 컬럼
    })

    try:
        out_df.attrs["section_label"] = SECTION_LABEL
    except Exception:
        pass

    return out_df, red
