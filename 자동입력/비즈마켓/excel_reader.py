# 비즈마켓 자동 입력 모듈의 상품 엑셀 읽기와 화면 입력값 변환을 담당한다.
# 양식 변환 모듈이 만든 등록 파일을 읽어 상품 목록과 화면 필드명 기준 사전을 반환한다.
import openpyxl
import os
import pandas as pd

from category_hanta_online import CATEGORY_MAP as _CAT_HANTA_ONLINE
from category_hanta_promo import CATEGORY_MAP as _CAT_HANTA_PROMO
from category_biz import CATEGORY_MAP as _CAT_BIZ

# 판매처 ID별 분류코드 사전을 선택해 등록 화면의 분류명 경로를 얻는다.
_CATEGORY_MAPS = {
    "hanta_online": _CAT_HANTA_ONLINE,
    "hanta_promo":  _CAT_HANTA_PROMO,
    "bizmall":      _CAT_BIZ,
}

# 엑셀 파일 경로 (None = 실행 시 파일 선택 다이얼로그로 설정)
EXCEL_PATH = None


# 엑셀 경로를 받아 XLS이면 XLSX로 변환한 경로를 반환하며 실패하면 원래 경로를 유지한다.
def ensure_xlsx(filepath):
    """
    엑셀 파일이 구형 .xls 포맷인 경우 pandas를 이용해 .xlsx로 자동 변환.
    변환 성공 시 새로운 .xlsx 경로를 반환하고, 아니면 원본 경로 반환.
    """
    # 1. 파일 확장자가 구형 XLS인지 확인한다.
    if filepath and str(filepath).lower().endswith(".xls"):
        new_path = str(filepath) + "x"  # .xls -> .xlsx
        try:
            # sheet_name=None 은 모든 시트를 읽어 dict 로 반환
            # 2. XLS의 모든 시트를 읽어 같은 이름의 XLSX 시트로 저장한다.
            df_dict = pd.read_excel(filepath, engine="xlrd", sheet_name=None)
            with pd.ExcelWriter(new_path, engine="openpyxl") as writer:
                for sheet_name, df in df_dict.items():
                    df.to_excel(writer, index=False, sheet_name=sheet_name)
            print(f"[엑셀 변환] {filepath} -> {new_path} 변환 완료")
            return new_path
        except Exception as e:
            print(f"[엑셀 변환 예외] {e}")
            return filepath
    return filepath


# 등록 양식 엑셀 경로를 받아 헤더 이름을 키로 하는 상품 사전 목록을 반환한다.
def load_products(excel_path=None):
    """엑셀에서 상품 데이터를 읽어 리스트로 반환.

    Returns:
        list[dict]: 각 상품 데이터 딕셔너리
    """
    # 1. 필요하면 XLSX로 변환한 뒤 통합 문서를 읽는다.
    path = excel_path or EXCEL_PATH
    path = ensure_xlsx(path)

    wb = openpyxl.load_workbook(path, read_only=True)
    
    # 2. result 시트가 있으면 사용하고 없으면 첫 시트를 읽는다.
    if "result" in wb.sheetnames:
        ws = wb["result"]
    else:
        # "result" 시트가 없으면 무조건 첫 번째 시트를 사용
        ws = wb[wb.sheetnames[0]]

    # 헤더 읽기
    headers = []
    # 3. 첫 행의 열 이름과 두 번째 행 이후 값을 대응시킨다.
    for cell in next(ws.iter_rows(min_row=1, max_row=1, values_only=True)):
        headers.append(cell)

    products = []
    for row in ws.iter_rows(min_row=2, values_only=True):
        item = {}
        for i, val in enumerate(row):
            if i < len(headers):
                item[headers[i]] = val
        products.append(item)

    wb.close()
    return products


# 등록 양식의 상품 사전을 받아 판매처 화면 필드명에 대응하는 입력 사전을 반환한다.
def parse_product(raw, mall_id=""):
    """raw 딕셔너리를 폼 입력에 필요한 형태로 변환.

    Returns:
        dict: 폼 필드명 기준 데이터
    """
    # 카테고리 코드 → 몰별 하드코딩 딕셔너리 조회
    # 1. 분류코드와 상품의 옵션·가격·배송 값을 입력 형식에 맞춘다.
    cat_parts = []
    # 2. 분류코드를 정수로 바꾸어 판매처별 경로 사전에서 찾는다.
    cat_code = raw.get("카테고리 코드")
    if cat_code is not None:
        cat_map = _CATEGORY_MAPS.get(mall_id, {})
        try:
            cat_parts = cat_map.get(int(cat_code), [])
        except (ValueError, TypeError):
            pass

    # 옵션 파싱: "색상|핑크, 블루" → title="색상", items="핑크, 블루"
    # 3. 옵션 문자열을 첫 파이프에서 나누어 유형과 값을 분리한다.
    option_raw = raw.get("옵션") or ""
    opt_title = ""
    opt_items = ""
    if "|" in str(option_raw):
        parts = str(option_raw).split("|", 1)
        opt_title = parts[0].strip()
        opt_items = parts[1].strip()

    # 과/면세: 1 → "T", 그 외 → "F"
    # 4. 과세 값 1은 T, 그 외는 F로 바꾸고 배송 값을 문자열로 준비한다.
    tax_val = raw.get("과/면세구분")
    is_tax = "T" if str(tax_val) == "1" else "F"

    # 배송방법: 숫자 → 문자열
    delivery = str(raw.get("배송방법") or "")
    delivery_fee = str(raw.get("배송비") or "0")

    # 상품정보제공 코드 (비즈마켓 select value가 "08" 형식이므로 2자리 zero-padding)
    # 5. 정보고시 분류코드는 앞에 0을 붙여 두 자리로 맞춘다.
    _gosi_raw = raw.get("상품정보제공 코드")
    try:
        gosi_code = str(int(float(_gosi_raw))).zfill(2) if _gosi_raw not in (None, "", "None") else ""
    except (ValueError, TypeError):
        gosi_code = str(_gosi_raw or "")

    # 정보고시 항목 1~16
    gosi_items = []
    # 6. 정보고시 항목 16개를 순서대로 모은다.
    for i in range(1, 17):
        key = f"정보고시 항목{i}"
        val = raw.get(key) or ""
        gosi_items.append(str(val))

    # 7. 등록 양식 열 이름을 화면 필드명과 대응시켜 반환한다.
    return {
        "category_parts": cat_parts,          # ["메리츠몰", "레저/스포츠", "스포츠"]
        "title": str(raw.get("상품명") or ""),
        "prdtCode": str(raw.get("업체상품관리코드") or ""),
        "isTax": is_tax,
        "brandName": str(raw.get("브랜드명") or ""),
        "imgURL": str(raw.get("상품이미지URL") or ""),
        "stock": str(raw.get("재고수량") or "00"),
        "marketPrice": str(raw.get("시장가격") or ""),
        "price": str(raw.get("판매가격") or ""),
        "originalPrice": str(raw.get("공급가격") or ""),
        "minOrderCnt": str(raw.get("최소구매수량") or ""),
        "orderUnit": str(raw.get("주문수량단위") or ""),
        "product": str(raw.get("제조사명") or ""),
        "placeOfOrigin": str(raw.get("생산지명") or ""),
        "gosiCode": gosi_code,
        "gosiItems": gosi_items,
        "content": str(raw.get("상품설명") or ""),
        "deliveryMethod": delivery,
        "deliveryFee": delivery_fee,
        "optionKind": str(raw.get("옵션타입") or ""),
        "optTitle": opt_title,
        "optItems": opt_items,
        "goodsSubContent": str(raw.get("상품 제안서 / 견적서 설명") or ""),
    }


if __name__ == "__main__":
    # 테스트
    products = load_products()
    print(f"총 {len(products)}개 상품 로딩")
    if products:
        parsed = parse_product(products[0])
        print(f"첫번째 상품: {parsed['title']}")
        print(f"카테고리: {parsed['category_parts']}")
        print(f"옵션: {parsed['optTitle']} / {parsed['optItems']}")
        print(f"판매가: {parsed['price']}, 공급가: {parsed['originalPrice']}")
