# 비즈마켓 자동 입력 모듈에서 상품 한 건의 등록 화면을 채운다.
# 화면 필드 사전을 받아 분류·가격·이미지·옵션 등을 입력하고 등록 알림 및 주소 변화를 확인한다.
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select
from selenium.common.exceptions import NoAlertPresentException

from image_downloader import download_image


# 하위 분류 후보가 비동기로 갱신되도록 선택 사이에 2초를 기다린다.
CATE_DELAY = 2  # 카테고리 드롭다운 AJAX 로딩 대기 (초)


# 브라우저에 열린 알림창을 찾아 수락하고 없으면 계속 진행한다.
def _accept_alert(driver, log_func=None):
    """열려있는 alert/confirm 대화상자를 즉시 수락. 없으면 조용히 무시."""
    # 1. 현재 알림창을 조회한다.
    try:
        alert = driver.switch_to.alert
        alert.accept()
        if log_func:
            log_func("  [alert] confirm 수락")
    except NoAlertPresentException:
        pass
    except Exception as e:
        if log_func:
            log_func(f"  [alert] 처리 실패: {e}")


# 진행 메시지와 출력 함수를 받아 지정 함수 또는 기본 출력으로 전달한다.
def _log(msg, log_func=None):
    # 1. 사용자 화면용 출력 함수가 지정되었는지 확인한다.
    if log_func:
        log_func(msg)
    else:
        print(msg)


# 브라우저·입력란 이름·값을 받아 기존 값을 지우고 문자열을 입력한다.
def safe_clear_and_type(driver, name, value, log_func=None):
    # 1. 빈 값은 건너뛰고 name 속성으로 입력란을 찾는다.
    if not value or value == "None":
        return
    try:
        el = driver.find_element(By.NAME, name)
        el.clear()
        el.send_keys(str(value))
    except Exception as e:
        _log(f"  [입력 실패] {name}: {e}", log_func)


# 브라우저·선택란 이름·값을 받아 일치하는 value 항목을 선택한다.
def safe_select(driver, name, value, log_func=None):
    # 1. 빈 값 여부를 확인한 뒤 Select 객체로 값을 지정한다.
    if not value or value == "None":
        return
    try:
        el = driver.find_element(By.NAME, name)
        Select(el).select_by_value(str(value))
    except Exception as e:
        _log(f"  [선택 실패] {name}: {e}", log_func)


# 브라우저·라디오 이름·값을 받아 대응하는 라디오 단추를 누른다.
def safe_radio_click(driver, name, value, log_func=None):
    # 1. name과 value가 같은 요소를 찾는다.
    if not value or value == "None":
        return
    try:
        el = driver.find_element(By.CSS_SELECTOR, f"input[name='{name}'][value='{value}']")
        driver.execute_script("arguments[0].click();", el)
    except Exception as e:
        _log(f"  [라디오 실패] {name}={value}: {e}", log_func)


# 상품의 분류명 경로를 받아 상위부터 선택하고 분류 추가 단추를 누른다.
def fill_category(driver, category_parts, mall_id="", log_func=None):
    """카테고리 드롭다운 선택 + 추가 버튼 클릭.

    HTML 분석 결과:
      - initCate() 는 각 몰 HTML의 <script> 태그에서 이미 자동 실행됨.
        → 다시 호출하면 드롭다운이 리셋되므로 호출하지 않는다.
      - 비즈마켓: initCate(3450) 처럼 mimUid 인자로 자동 실행, cate_1 옵션 이미 채워짐.
      - 한타 계열: initCate() 인자 없이 자동 실행, cate_1 옵션 이미 채워짐.
    """
    # 1. 분류 경로가 있는지 확인한다.
    if not category_parts:
        _log("  [카테고리] 정보 없음, skip", log_func)
        return

    time.sleep(1)  # 페이지 완전 로드 대기 (initCate AJAX 완료 보장)

    # 2. 화면의 세 단계 분류 선택란을 경로 순서와 대응시킨다.
    selectors = ["cate_1", "cate_2", "cate_3"]

    for i, part in enumerate(category_parts):
        if i >= len(selectors):
            break
        sel_id = selectors[i]
        try:
            el = driver.find_element(By.ID, sel_id)
            select = Select(el)

            matched = False
            # 정확 매칭
            # 3. 표시 이름의 완전 일치를 먼저 찾고 없으면 부분 일치 후보를 찾는다.
            for option in select.options:
                if option.text.strip() == part.strip():
                    select.select_by_value(option.get_attribute("value"))
                    matched = True
                    break
            # 부분 매칭
            if not matched:
                for option in select.options:
                    if part.strip() in option.text.strip():
                        select.select_by_value(option.get_attribute("value"))
                        matched = True
                        break

            # 4. 선택 후 알림창을 처리하고 하위 분류 로딩을 기다린다.
            if matched:
                _accept_alert(driver, log_func)
                _log(f"  [카테고리] {sel_id} = {part}", log_func)
                time.sleep(CATE_DELAY)
            else:
                _log(f"  [카테고리] {sel_id}에서 '{part}' 못 찾음", log_func)
        except Exception as e:
            _log(f"  [카테고리 실패] {sel_id}: {e}", log_func)

    # 추가 버튼
    # 5. 선택한 분류를 등록 목록에 추가한다.
    try:
        add_btn = driver.find_element(By.CSS_SELECTOR, "img[alt='추가']")
        add_btn.click()
        _log("  [카테고리] 추가 버튼 클릭", log_func)
        time.sleep(0.5)
        _accept_alert(driver, log_func)  # 추가 버튼 클릭 후 뜨는 무효 얼럿("대분류 선택해주세요") 제거
    except Exception as e:
        _log(f"  [카테고리] 추가 버튼 실패: {e}", log_func)


# 상품 이미지 주소를 받아 임시 파일로 내려받고 업로드 입력란에 전달한다.
def fill_image(driver, img_url, log_func=None):
    # 1. 이미지 주소가 비어 있는지 확인한다.
    if not img_url or img_url == "None":
        _log("  [이미지] URL 없음, skip", log_func)
        return
    # 2. image_downloader가 반환한 파일 경로를 이미지 입력란에 전달한다.
    filepath = download_image(img_url)
    if not filepath:
        _log("  [이미지] 다운로드 실패", log_func)
        return
    try:
        el = driver.find_element(By.NAME, "imgB")
        el.send_keys(filepath)
        _log(f"  [이미지] 업로드 완료", log_func)
    except Exception as e:
        _log(f"  [이미지 실패] {e}", log_func)


# 판매가와 공급가를 받아 정수로 입력하고 가격란의 변경 완료 이벤트를 발생시킨다.
def fill_price(driver, price, original_price, log_func=None):
    # 1. 유효한 판매가가 있으면 해당 입력란부터 채운다.
    if price and price != "None":
        el = driver.find_element(By.NAME, "price")
        el.clear()
        el.send_keys(str(int(float(price))))
        # 입력 후 blur 이벤트를 보내 판매처 화면의 가격 계산이 반영되게 한다.
        driver.execute_script("arguments[0].dispatchEvent(new Event('blur'));", el)
        _log(f"  [판매가] {int(float(price))}", log_func)
        time.sleep(0.3)

    # 2. 공급가도 같은 방식으로 정수화해 입력한다.
    if original_price and original_price != "None":
        el = driver.find_element(By.NAME, "originalPrice")
        el.clear()
        el.send_keys(str(int(float(original_price))))
        driver.execute_script("arguments[0].dispatchEvent(new Event('blur'));", el)
        _log(f"  [공급가] {int(float(original_price))}", log_func)
        time.sleep(0.3)


# 정보고시 분류코드와 항목 목록을 받아 화면에서 분류 선택 후 값을 입력한다.
def fill_gosi(driver, gosi_code, gosi_items, log_func=None):
    # 1. 고시 분류코드가 있는지 확인한다.
    if not gosi_code or gosi_code == "None":
        return
    try:
        el = driver.find_element(By.ID, "gosiCode")
        Select(el).select_by_value(str(gosi_code))
        # select_by_value가 onchange를 즉시 트리거 → alert 즉시 처리
        _accept_alert(driver, log_func)
        time.sleep(0.5)

        _log(f"  [상품정보표시] 분류 = {gosi_code}", log_func)

        # 2. 정보고시 항목을 두 자리 번호가 붙은 입력란에 순서대로 넣는다.
        for i, val in enumerate(gosi_items):
            if not val or val == "None":
                continue
            field_id = f"strGosiEtc{i+1:02d}"
            try:
                textarea = driver.find_element(By.ID, field_id)
                if textarea.is_displayed():
                    textarea.clear()
                    textarea.send_keys(str(val))
            except Exception:
                pass
    except Exception as e:
        _log(f"  [상품정보표시 실패] {e}", log_func)


# 상품설명 HTML을 받아 숨은 입력란과 편집기 본문에 반영한다.
def fill_content(driver, html_content, log_func=None):
    # 1. 빈 설명은 건너뛰고 원본 HTML을 입력란에 넣는다.
    if not html_content or html_content == "None":
        return
    try:
        driver.execute_script(
            "document.getElementById('content').value = arguments[0];",
            html_content
        )
        # 2. 상품설명 편집기 iframe에도 같은 HTML을 반영한다.
        try:
            driver.execute_script(
                "document.getElementById('content_iframe').contentDocument.body.innerHTML = arguments[0];",
                html_content
            )
        except Exception:
            pass
        _log("  [상품설명] HTML 주입 완료", log_func)
    except Exception as e:
        _log(f"  [상품설명 실패] {e}", log_func)


# 배송방법 코드와 배송비를 받아 라디오와 선불 금액 입력란을 채운다.
def fill_delivery(driver, method, fee, log_func=None):
    # 1. 배송방법이 있는지 확인한다.
    if not method or method == "None":
        return
    safe_radio_click(driver, "deliveryMethod", method, log_func)
    _log(f"  [배송] 방법={method}", log_func)
    # 2. 배송방법 102이고 유효한 금액이 있으면 선불 배송비를 채운다.
    if method == "102" and fee and fee != "0" and fee != "None":
        time.sleep(0.3)
        safe_clear_and_type(driver, "deliveryFeePrepay", fee, log_func)


# 옵션 종류·이름·값을 받아 화면의 옵션타입과 첫 옵션 묶음을 채운다.
def fill_option(driver, option_kind, opt_title, opt_items, log_func=None):
    # 1. 옵션타입 라디오를 선택해 입력란을 준비한다.
    if not option_kind or option_kind == "None":
        return
    safe_radio_click(driver, "optionKind", option_kind, log_func)
    time.sleep(0.5)

    # 2. 옵션타입 100이면 첫 옵션 이름과 값 목록을 입력한다.
    if option_kind == "100" and opt_title:
        try:
            titles = driver.find_elements(By.NAME, "optTitle100")
            items = driver.find_elements(By.NAME, "optItem100")
            if titles:
                titles[0].clear()
                titles[0].send_keys(opt_title)
            if items:
                items[0].clear()
                items[0].send_keys(opt_items)
            _log(f"  [옵션] {opt_title}: {opt_items[:40]}", log_func)
        except Exception as e:
            _log(f"  [옵션 실패] {e}", log_func)


# 진행 알림 함수·필드 ID·상태를 받아 화면 갱신 함수로 전달한다.
def _step(cb, step_id, status):
    """step_callback 헬퍼. cb가 None이면 무시."""
    # 1. 알림 함수가 있을 때만 호출한다.
    if cb:
        cb(step_id, status)


# 브라우저와 상품 입력 사전을 받아 각 필드를 채우고 진행 상태를 알린다.
def fill_product(driver, data, mall_id="", log_func=None, step_callback=None):
    """상품 데이터 1건을 폼에 입력.

    Args:
        mall_id: malls.json의 id 값 (예: "biz_meritz", "hanta_online")
        step_callback: 진행 상태 콜백 fn(step_id, status)
    """
    # 1. 로그와 필드별 상태 알림 함수를 준비한다.
    L = log_func
    SC = step_callback

    # 1. 카테고리
    _step(SC, "category", "running")
    try:
        fill_category(driver, data["category_parts"], mall_id=mall_id, log_func=L)
        _step(SC, "category", "ok")
    except Exception as e:
        _log(f"  [카테고리 전체 실패 - 중단 방지] {e}", L)
        _step(SC, "category", "error")

    # 2. 상품명
    _step(SC, "title", "running")
    try:
        if not data["title"] or data["title"] == "None":
            _log("  [경고!!] 엑셀에서 '상품명' 항목을 찾지 못했습니다. 엑셀 파일 헤더명을 확인하세요.", L)
        safe_clear_and_type(driver, "title", data["title"], L)
        _log(f"  [상품명] {data['title'][:50]}", L)
        _step(SC, "title", "ok")
    except Exception as e:
        _step(SC, "title", "error")

    # 3. 상품코드
    _step(SC, "prdtCode", "running")
    try:
        safe_clear_and_type(driver, "prdtCode", data["prdtCode"], L)
        _step(SC, "prdtCode", "ok")
    except Exception as e:
        _step(SC, "prdtCode", "error")

    # 4. 과/면세
    _step(SC, "isTax", "running")
    try:
        safe_select(driver, "isTax", data["isTax"], L)
        _step(SC, "isTax", "ok")
    except Exception as e:
        _step(SC, "isTax", "error")

    # 5. 브랜드
    _step(SC, "brand", "running")
    try:
        # 판매처 ID에 따라 브랜드 자유 입력란 또는 브랜드 선택란을 사용한다.
        if mall_id == "bizmall":
            safe_clear_and_type(driver, "brandName", data["brandName"], L)
            _log(f"  [브랜드] {data['brandName']}", L)
        else:
            brand_name = data.get("brandName", "")
            if brand_name and brand_name != "None":
                select_el = driver.find_element(By.NAME, "brand")
                sel = Select(select_el)
                matched = False
                for opt in sel.options:
                    if opt.text.strip() == brand_name.strip():
                        sel.select_by_value(opt.get_attribute("value"))
                        matched = True
                        break
                if not matched:
                    _log(f"  [브랜드] select에서 '{brand_name}' 못 찾음, skip", L)
                else:
                    _log(f"  [브랜드] {brand_name}", L)
        _step(SC, "brand", "ok")
    except Exception as e:
        _log(f"  [브랜드 실패] {e}", L)
        _step(SC, "brand", "error")

    # 6. 큰이미지
    _step(SC, "image", "running")
    try:
        fill_image(driver, data["imgURL"], L)
        _step(SC, "image", "ok")
    except Exception as e:
        _step(SC, "image", "error")

    # 7. 재고수량
    _step(SC, "stock", "running")
    try:
        safe_clear_and_type(driver, "stock", data["stock"], L)
        _step(SC, "stock", "ok")
    except Exception as e:
        _step(SC, "stock", "error")

    # 8. 시중가격
    _step(SC, "marketPrice", "running")
    try:
        if data["marketPrice"] and data["marketPrice"] != "None":
            el = driver.find_element(By.NAME, "marketPrice")
            el.clear()
            el.send_keys(str(int(float(data["marketPrice"]))))
        _step(SC, "marketPrice", "ok")
    except Exception:
        _log(f"  [시중가격] readonly 또는 입력 불가", L)
        _step(SC, "marketPrice", "error")

    # 9-10. 판매가 + 공급가
    _step(SC, "price", "running")
    try:
        # 판매가·공급가는 fill_price가 함께 처리하고 각각의 진행 상태를 갱신한다.
        fill_price(driver, data["price"], data["originalPrice"], L)
        _step(SC, "price", "ok")
    except Exception as e:
        _step(SC, "price", "error")

    _step(SC, "originalPrice", "running")
    _step(SC, "originalPrice", "ok")  # fill_price에서 함께 처리됨

    # 11. 최소구매수량
    _step(SC, "minOrderCnt", "running")
    try:
        safe_clear_and_type(driver, "minOrderCnt", data["minOrderCnt"], L)
        _step(SC, "minOrderCnt", "ok")
    except Exception as e:
        _step(SC, "minOrderCnt", "error")

    # 12. 주문단위
    _step(SC, "orderUnit", "running")
    try:
        safe_clear_and_type(driver, "orderUnit", data["orderUnit"], L)
        _step(SC, "orderUnit", "ok")
    except Exception as e:
        _step(SC, "orderUnit", "error")

    # 13. 제조사
    _step(SC, "product", "running")
    try:
        safe_clear_and_type(driver, "product", data["product"], L)
        _step(SC, "product", "ok")
    except Exception as e:
        _step(SC, "product", "error")

    # 14. 원산지
    _step(SC, "origin", "running")
    try:
        safe_clear_and_type(driver, "placeOfOrigin", data["placeOfOrigin"], L)
        _step(SC, "origin", "ok")
    except Exception as e:
        _step(SC, "origin", "error")

    # 15. 상품정보표시
    _step(SC, "gosi", "running")
    try:
        fill_gosi(driver, data["gosiCode"], data["gosiItems"], L)
        _step(SC, "gosi", "ok")
    except Exception as e:
        _step(SC, "gosi", "error")

    # 16. 상품설명
    _step(SC, "content", "running")
    try:
        fill_content(driver, data["content"], L)
        _step(SC, "content", "ok")
    except Exception as e:
        _step(SC, "content", "error")

    # 17-18. 배송비
    _step(SC, "delivery", "running")
    try:
        fill_delivery(driver, data["deliveryMethod"], data["deliveryFee"], L)
        _step(SC, "delivery", "ok")
    except Exception as e:
        _step(SC, "delivery", "error")

    # 19-20. 옵션
    _step(SC, "option", "running")
    try:
        fill_option(driver, data["optionKind"], data["optTitle"], data["optItems"], L)
        _step(SC, "option", "ok")
    except Exception as e:
        _step(SC, "option", "error")

    # 21. 상품 제안서/견적서 설명
    _step(SC, "subContent", "running")
    try:
        if data["goodsSubContent"] and data["goodsSubContent"] != "None":
            el = driver.find_element(By.NAME, "goodsSubContent")
            el.clear()
            el.send_keys(data["goodsSubContent"])
        _step(SC, "subContent", "ok")
    except Exception:
        _step(SC, "subContent", "error")


# 등록 단추를 누르고 알림 문구·주소 변화를 확인해 등록 판단 결과를 반환한다.
def click_submit(driver, log_func=None) -> bool:
    """확인 버튼 클릭 → confirm 대화상자 수락 → 실제 등록 성공 여부 반환."""
    # 1. 등록 페이지를 구분할 주소 문자열을 준비한다.
    reg_keyword = "goods_reg.asp"
    try:
        # 2. 등록 확인 단추를 누르고 나타난 알림 문구를 읽는다.
        btn = driver.find_element(By.CSS_SELECTOR, "img[src*='bu_confirm']")
        btn.click()
        time.sleep(1)

        try:
            alert = driver.switch_to.alert
            alert_text = alert.text
            alert.accept()
            # 유효성 오류 alert 감지 (카테고리·필수값 등)
            # 3. 필수 입력·선택 관련 문구가 있으면 입력 검증 실패로 판단한다.
            if any(k in alert_text for k in ("선택", "입력", "필수", "확인")):
                _log(f"  [등록 실패] 유효성 오류 alert: {alert_text}", log_func)
                return False
            _log(f"  [등록] confirm 수락 → 등록 진행 중...", log_func)
        except NoAlertPresentException:
            _log("  [등록] confirm 대화상자 없음", log_func)

        time.sleep(3)

        # URL이 여전히 등록 페이지면 등록 실패
        try:
            # 4. 대기 후에도 등록 페이지 주소가 남아 있으면 실패로 판단한다.
            if reg_keyword in driver.current_url:
                _log("  [등록 실패] 페이지 이동 없음 (등록 안 됨)", log_func)
                return False
        except Exception:
            pass

        return True

    except Exception as e:
        _log(f"  [등록 실패] {e}", log_func)
        return False
