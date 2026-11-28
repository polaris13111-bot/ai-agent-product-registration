# -*- coding: utf-8 -*-
# 베네피아 자동 입력 모듈의 상품 엑셀 읽기와 화면 입력값 변환을 담당한다.
# 양식 변환 모듈이 만든 등록 파일을 읽어 상품 목록과 화면 필드명 기준 사전을 반환한다.
import openpyxl
import pandas as pd


# 엑셀 경로를 받아 XLS이면 XLSX로 변환한 경로를 반환하며 실패하면 원래 경로를 유지한다.
def ensure_xlsx(filepath):
    # 1. 파일 확장자가 구형 XLS인지 확인한다.
    if filepath and str(filepath).lower().endswith(".xls"):
        new_path = str(filepath) + "x"
        try:
            # 2. XLS의 모든 시트를 읽어 같은 이름의 XLSX 시트로 저장한다.
            df_dict = pd.read_excel(filepath, engine="xlrd", sheet_name=None)
            with pd.ExcelWriter(new_path, engine="openpyxl") as writer:
                for sheet_name, df in df_dict.items():
                    df.to_excel(writer, index=False, sheet_name=sheet_name)
            print(f"[엑셀 변환] {filepath} -> {new_path}")
            return new_path
        except Exception as e:
            print(f"[엑셀 변환 오류] {e}")
            return filepath
    return filepath


# 등록 양식 엑셀 경로를 받아 헤더 이름을 키로 하는 상품 사전 목록을 반환한다.
def load_products(excel_path):
    """
    베네피아 엑셀 구조:
      1행: 컬럼 헤더
      2행: 필수/선택 설명 (스킵)
      3행~: 실제 데이터
    """
    # 1. 필요하면 XLSX로 변환한 뒤 통합 문서를 읽는다.
    path = ensure_xlsx(excel_path)
    wb = openpyxl.load_workbook(path, read_only=True)
    ws = wb[wb.sheetnames[0]]

    # 2. 첫 행을 열 이름으로 읽고 필수·선택 안내인 두 번째 행은 건너뛴다.
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return []

    headers = [str(h) if h is not None else "" for h in rows[0]]

    # 2행(인덱스1)은 필수/선택 설명행 → 스킵, 3행(인덱스2)부터 실제 데이터
    products = []
    # 3. 세 번째 행부터 값이 있는 상품만 사전으로 모은다.
    for row in rows[2:]:
        item = {}
        for i, val in enumerate(row):
            if i < len(headers):
                item[headers[i]] = val
        # 모두 None인 행은 건너뜀
        if any(v is not None and str(v).strip() != "" for v in row):
            products.append(item)

    wb.close()
    return products


# 등록 양식의 상품 사전을 받아 판매처 화면 필드명에 대응하는 입력 사전을 반환한다.
def parse_product(raw, mall_id="benepia"):
    """엑셀 raw 딕셔너리 → 폼 입력용 딕셔너리 변환."""

    # 1. 분류코드와 상품의 옵션·가격·배송 값을 입력 형식에 맞춘다.
    # 현재 상품의 열 이름과 기본값을 받아 빈 값 표기를 정리한 문자열을 반환한다.
    def _str(key, default=""):
        # 1. 원본 사전에서 해당 열의 값을 읽는다.
        v = raw.get(key)
        if v is None:
            return default
        s = str(v).strip()
        return "" if s in ("None", "nan") else s

    # 현재 상품의 열 이름과 기본값을 받아 정수 문자열 또는 기본값을 반환한다.
    def _int_str(key, default="0"):
        # 1. 값을 숫자로 변환할 수 있는지 확인한다.
        v = raw.get(key)
        try:
            return str(int(float(v))) if v not in (None, "", "nan") else default
        except (ValueError, TypeError):
            return default

    # 카테고리 코드: "OM958001" 형태
    category_code = _str("카테고리")

    # 2. 과세 코드와 판매 시작·종료일을 화면 입력 형식으로 준비한다.
    # 과세기준: Excel "1"=과세 "2"=면세 "3"=영세 "4"=상품권
    tax_val = _str("과세기준", "1")

    # 판매기간
    sale_fr = _str("상품판매 시작일")
    sale_to = _str("상품판매 종료일")
    # 날짜 형식 정리 (2026-05-23 → 20260523)
    sale_fr_date = sale_fr.replace("-", "")[:8] if sale_fr else ""
    sale_to_date = sale_to.replace("-", "")[:8] if sale_to else ""

    # 배송비 설정: Excel "1" → "01"(무료), "2" → "02"(고정) ...
    # 3. 배송비 설정 코드를 두 자리 문자열로 맞춘다.
    fee_set_raw = _str("배송비 설정", "1")
    try:
        fee_set_cd = str(int(float(fee_set_raw))).zfill(2)
    except (ValueError, TypeError):
        fee_set_cd = "01"

    # 검색키워드: "보풀제거기|무선|전동|보풀" → 5개 리스트
    # 4. 파이프 구분 검색어를 최대 다섯 개로 맞추고 빈 자리를 채운다.
    keyword_raw = _str("검색키워드")
    keywords = [k.strip() for k in keyword_raw.split("|")] if keyword_raw else []
    keywords = (keywords + [""] * 5)[:5]

    # 담당MD: 엑셀 값 그대로 사용
    duty_md = _str("담당MD")

    # 상품정보제공고시: "891011" → select value
    gosi_code = _str("상품정보제공고시")

    # 상품정보제공고시 항목: "1|상세페이지 참조\n2|상세페이지 참조\n..." 형태
    # 5. 정보고시 항목의 번호와 값을 파이프로 나누어 값만 모은다.
    gosi_items_raw = _str("상품정보제공고시 항목")
    gosi_items = []
    for line in gosi_items_raw.split("\n"):
        line = line.strip()
        if "|" in line:
            parts = line.split("|", 1)
            gosi_items.append(parts[1].strip() if len(parts) > 1 else "")
        elif line:
            gosi_items.append(line)

    # 옵션
    # 6. 옵션과 지역 추가배송비를 읽어 화면 필드 사전에 합친다.
    opt_kind = _str("옵션종류")
    opt_name = _str("옵션명")
    opt_values = _str("옵션값")

    # 제주/도서산간 추가배송비
    jeju_fee = _int_str("제주 추가배송비", "0")
    island_fee = _int_str("도서산간 추가배송비", "0")
    use_island = jeju_fee != "0" or island_fee != "0"

    # 7. 양식 열 이름을 판매처 등록 화면의 실제 필드명으로 대응시켜 반환한다.
    return {
        "category_code":   category_code,            # "OM958001"
        "prdTypCd":        _str("상품종류", "1"),     # "1"=일반, "8"=화끈딜
        "opnFgChk":        _str("노출 디바이스", "0"), # "0"=전체, "2"=모바일전용
        "prdNm":           _str("상품명"),
        "manufr":          _str("제조사"),
        "modelNm":         _str("모델명"),
        "orgPlc":          _str("원산지"),
        "orgPlcDtl":       _str("상세 원산지명"),
        "purcOrgnPrc":     _int_str("원가"),
        "dispPrc":         _int_str("소비자가격"),
        "salePrc":         _int_str("판매가격"),
        "taxPtrnCd":       tax_val,
        "dispPrdTotQty":   _int_str("재고수량", "999"),
        "salesPtrnCd":     _str("매출유형", "1"),
        "dutyMdId":        duty_md,
        "dispSaleFrDt":    sale_fr_date,             # "20260523"
        "dispSaleToDt":    sale_to_date,             # "20401231"
        "srchAbleYn":      _str("검색허용여부", "Y"),
        "keywords":        keywords,                  # ["보풀제거기", "무선", ...]
        "shcrtAbleYn":     _str("주문신청방식", "Y"),
        "delryFeeSetCd":   fee_set_cd,               # "01"=무료, "02"=고정 ...
        "deliveryFee":     _int_str("배송비", "0"),
        "useIsland":       use_island,
        "jejuDlvCst":      jeju_fee,
        "islandDlvCst":    island_fee,
        "retunDelryFee":   _int_str("반품배송비", "0"),
        "rtnGdExchDesc":   _str("반품 안내"),
        "imgMainFile":     _str("상품 기본 이미지"),   # "klelr_d1.jpg"
        "imgMobFile":      _str("모바일 Main 이미지"), # "klelr_d1.jpg"
        "webDetailImg":    _str("웹 상품상세"),        # "klelr_s1.jpg"
        "mobDetailImg":    _str("모바일 상품상세"),
        "gosiCode":        gosi_code,                # "891011"
        "gosiItems":       gosi_items,               # ["상세페이지 참조", ...]
        "optKind":         opt_kind,
        "optName":         opt_name,
        "optValues":       opt_values,
    }
