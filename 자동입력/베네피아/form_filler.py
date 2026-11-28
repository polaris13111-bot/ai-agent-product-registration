# -*- coding: utf-8 -*-
# 베네피아 자동 입력 모듈에서 상품 한 건의 등록 화면을 채운다.
# 상품 입력 사전과 브라우저를 받아 분류표의 경로·가격·배송·이미지·정보고시를 입력한다.
import os
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import Select, WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import NoAlertPresentException, TimeoutException


# 진행 메시지와 출력 함수를 받아 지정 함수 또는 기본 출력으로 전달한다.
def _log(msg, log_func=None):
    # 1. 사용자 화면용 출력 함수가 지정되었는지 확인한다.
    if log_func:
        log_func(msg)
    else:
        print(msg)


# 진행 알림 함수·필드 ID·상태를 받아 화면 갱신 함수로 전달한다.
def _step(cb, step_id, status):
    # 1. 알림 함수가 있을 때만 호출한다.
    if cb:
        cb(step_id, status)


# 브라우저에 열린 알림창을 찾아 수락하고 없으면 계속 진행한다.
def _accept_alert(driver, log_func=None):
    # 1. 현재 알림창을 조회한다.
    try:
        alert = driver.switch_to.alert
        alert.accept()
    except NoAlertPresentException:
        pass
    except Exception as e:
        _log(f"  [alert] 처리 실패: {e}", log_func)


# 브라우저·입력란 ID·값을 받아 기존 값을 비우고 문자열을 입력한다.
def _type_field(driver, field_id, value, log_func=None):
    """id로 필드 찾아서 입력."""
    # 1. 빈 값은 건너뛰고 ID로 입력란을 찾는다.
    if not value or str(value) in ("", "None", "nan"):
        return
    try:
        el = driver.find_element(By.ID, field_id)
        driver.execute_script("arguments[0].value = '';", el)
        el.send_keys(str(value))
    except Exception as e:
        _log(f"  [입력 실패] #{field_id}: {e}", log_func)


# 브라우저·선택란 ID·값을 받아 해당 선택 항목을 지정한다.
def _select_by_value(driver, field_id, value, log_func=None):
    """id로 select 찾아서 값 선택."""
    # 1. 빈 값은 건너뛰고 선택란의 value와 대응시킨다.
    if not value or str(value) in ("", "None", "nan"):
        return
    try:
        el = driver.find_element(By.ID, field_id)
        Select(el).select_by_value(str(value))
    except Exception as e:
        _log(f"  [선택 실패] #{field_id}={value}: {e}", log_func)


# 분류코드와 분류표 경로를 받아 일치하는 분류명 경로 또는 None을 반환한다.
def category_path_for_code(code, catalog_path):
    """통합분류기의 분류표에서 코드에 해당하는 A~D열 이름을 읽는다."""
    # 1. 분류표를 값 기준 읽기 전용으로 연다.
    from openpyxl import load_workbook

    workbook = load_workbook(catalog_path, read_only=True, data_only=True)
    try:
        rows = workbook.active.iter_rows(values_only=True)
        headers = next(rows)
        # 2. 표준카테고리 열의 코드와 입력 코드를 비교해 A~D열의 분류명을 반환한다.
        code_index = headers.index("표준카테고리")
        for row in rows:
            if row[code_index] is not None and str(row[code_index]).strip() == str(code).strip():
                return [str(name).strip() for name in row[:4]
                        if name is not None and str(name).strip()]
        return None
    # 3. 경로를 찾았는지와 관계없이 통합 문서를 닫는다.
    finally:
        workbook.close()


# 분류코드와 분류표를 받아 상위부터 분류명을 선택하고 실제 선택 코드가 같은지 확인한다.
def fill_category(driver, category_code, catalog_path, log_func=None):
    """분류표 이름으로 상위부터 선택하고 실제 선택 코드로 종료를 확인한다."""
    # 1. 분류표에서 입력 분류코드의 경로를 조회한다.
    names = category_path_for_code(category_code, catalog_path)
    if not names:
        raise ValueError(f"분류표에서 코드 '{category_code}'의 경로를 찾지 못했습니다.")

    category_code = str(category_code).strip()
    # 2. 상위 분류부터 이름으로 선택하고 하위 선택란이 준비되기를 기다린다.
    for level, name in enumerate(names, start=1):
        label = " ".join(name.split())
        sel_id = f"pdStdClsLevelList{level}"
        div_id = f"PdStdClsLevelDiv{level}"

        # 현재 브라우저를 받아 표시·활성 상태와 후보 이름이 준비된 선택란 또는 False를 반환한다.
        def ready_select(current_driver):
            # 1. 알림창을 닫고 해당 분류 단계가 표시되는지 확인한다.
            _accept_alert(current_driver, log_func)
            if not current_driver.find_element(By.ID, div_id).is_displayed():
                return False
            element = current_driver.find_element(By.ID, sel_id)
            if not element.is_displayed() or not element.is_enabled():
                return False
            select = Select(element)
            if any(option.get_attribute("value") and " ".join(option.text.split()) == label
                   for option in select.options):
                return select
            return False

        # 3. 해당 단계의 이름이 나타날 때까지 최대 5초 동안 0.1초 간격으로 확인한다.
        try:
            select = WebDriverWait(driver, 5, poll_frequency=0.1).until(ready_select)
        except TimeoutException as exc:
            raise ValueError(
                f"분류 {level}단계 '{name}' 옵션을 5초 안에 찾지 못했습니다 ({sel_id})."
            ) from exc

        # 4. 보이는 이름으로 선택한 뒤 실제 value가 입력 분류코드와 같은지 확인한다.
        select.select_by_visible_text(label)
        _accept_alert(driver, log_func)
        selected_code = select.first_selected_option.get_attribute("value")
        _log(f"  [카테고리] {level}단계 '{name}' 선택: {selected_code}", log_func)
        if selected_code == category_code:
            return

    # 5. 끝까지 선택해도 코드가 일치하지 않으면 오류로 알린다.
    raise ValueError(
        f"분류 {level}단계 '{name}'의 선택 값 '{selected_code}'이 "
        f"입력 코드 '{category_code}'와 다릅니다."
    )


# 입력란 ID·이미지 파일명·기본 경로를 받아 존재하는 파일을 업로드 입력란에 전달한다.
def fill_image(driver, field_id, img_filename, img_base_path, log_func=None):
    """파일 업로드 input에 절대경로 입력."""
    # 1. 비어 있는 이미지 파일명은 건너뛴다.
    if not img_filename or img_filename in ("", "None", "nan"):
        _log(f"  [이미지] #{field_id} 파일명 없음, skip", log_func)
        return

    # 2. 기본 경로와 파일명을 합쳐 실제 업로드 파일 존재를 확인한다.
    full_path = os.path.join(img_base_path, img_filename) if img_base_path else img_filename

    if not os.path.exists(full_path):
        _log(f"  [이미지] 파일 없음: {full_path}", log_func)
        return

    # 3. 숨은 파일 입력란을 표시 상태로 바꾸고 경로를 전달한다.
    try:
        # hidden file input에 직접 경로 전달
        el = driver.find_element(By.ID, field_id)
        driver.execute_script("arguments[0].style.display = 'block';", el)
        el.send_keys(full_path)
        time.sleep(0.5)
        _log(f"  [이미지] #{field_id} 업로드: {img_filename}", log_func)
    except Exception as e:
        _log(f"  [이미지] #{field_id} 실패: {e}", log_func)


# 판매 시작·종료일을 받아 화면 날짜 형식으로 바꾸어 입력한다.
def fill_sale_period(driver, fr_date, to_date, log_func=None):
    """판매기간: YYYYMMDD 형식 → datepicker input에 YYYY-MM-DD 형식으로 입력."""
    # 1. 날짜 형식을 맞출 보조 함수를 준비한다.
    # 날짜 문자열을 받아 8자리이면 YYYY-MM-DD 형식으로 반환한다.
    def _fmt(d):
        # 1. 하이픈과 앞뒤 공백을 정리한다.
        d = str(d).replace("-", "").strip()
        if len(d) == 8:
            return f"{d[:4]}-{d[4:6]}-{d[6:8]}"
        return d

    # 2. 시작·종료일을 각각 YYYY-MM-DD 형태로 정리한다.
    fr = _fmt(fr_date)
    to = _fmt(to_date)

    # 3. 날짜 값이 있는 입력란에 브라우저 스크립트로 값을 지정한다.
    if fr:
        try:
            el = driver.find_element(By.ID, "dispSaleFrDt")
            driver.execute_script("arguments[0].value = arguments[1];", el, fr)
            _log(f"  [판매기간] 시작: {fr}", log_func)
        except Exception as e:
            _log(f"  [판매기간] 시작일 실패: {e}", log_func)

    if to:
        try:
            el = driver.find_element(By.ID, "dispSaleToDt")
            driver.execute_script("arguments[0].value = arguments[1];", el, to)
            _log(f"  [판매기간] 종료: {to}", log_func)
        except Exception as e:
            _log(f"  [판매기간] 종료일 실패: {e}", log_func)


# 브라우저와 검색키워드 목록을 받아 최대 다섯 입력란에 값을 채운다.
def fill_keywords(driver, keywords, log_func=None):
    """검색키워드 5개 필드에 입력."""
    # 1. 빈 키워드는 건너뛰고 순서대로 입력한다.
    for i, kw in enumerate(keywords[:5], start=1):
        if not kw:
            continue
        try:
            el = driver.find_element(By.ID, f"keywrd{i}")
            driver.execute_script("arguments[0].value = '';", el)
            el.send_keys(kw)
        except Exception as e:
            _log(f"  [키워드] keywrd{i} 실패: {e}", log_func)
    _log(f"  [키워드] {[k for k in keywords if k]}", log_func)


# 배송비 코드와 금액·지역 추가배송비를 받아 라디오 및 금액 입력란을 채운다.
def fill_delivery(driver, fee_set_cd, delivery_fee, use_island, jeju_fee, island_fee, log_func=None):
    """배송비 설정 라디오 선택 및 금액 입력."""
    # 1. 배송비 설정 코드가 있는지 확인한다.
    if not fee_set_cd:
        return
    try:
        radio = driver.find_element(By.CSS_SELECTOR, f"input[name='delryFeeSetCd'][value='{fee_set_cd}']")
        driver.execute_script("arguments[0].click();", radio)
        _log(f"  [배송] delryFeeSetCd={fee_set_cd}", log_func)
        time.sleep(0.3)
        _accept_alert(driver, log_func)
    except Exception as e:
        _log(f"  [배송] 라디오 선택 실패: {e}", log_func)
        return

    # 금액 입력 (고정 배송비)
    # 2. 고정 배송비 코드 02인 경우 고정 금액 입력란을 채운다.
    if fee_set_cd == "02" and delivery_fee and delivery_fee != "0":
        try:
            el = driver.find_element(By.ID, "fixText")
            driver.execute_script("arguments[0].removeAttribute('disabled');", el)
            el.clear()
            el.send_keys(str(delivery_fee))
        except Exception as e:
            _log(f"  [배송] fixText 입력 실패: {e}", log_func)

    # 제주/도서산간
    # 3. 지역 추가배송비 사용 여부에 따라 체크박스와 제주·도서산간 금액을 입력한다.
    if use_island:
        try:
            chk = driver.find_element(By.ID, "deliveryIsIsland")
            if not chk.is_selected():
                driver.execute_script("arguments[0].click();", chk)
                time.sleep(0.3)
            if jeju_fee and jeju_fee != "0":
                el = driver.find_element(By.ID, "jejuDlvCst")
                driver.execute_script("arguments[0].removeAttribute('disabled');", el)
                el.clear()
                el.send_keys(str(jeju_fee))
            if island_fee and island_fee != "0":
                el = driver.find_element(By.ID, "islandDlvCst")
                driver.execute_script("arguments[0].removeAttribute('disabled');", el)
                el.clear()
                el.send_keys(str(island_fee))
            _log(f"  [배송] 제주={jeju_fee}원 / 도서산간={island_fee}원", log_func)
        except Exception as e:
            _log(f"  [배송] 제주/도서산간 실패: {e}", log_func)


# 정보고시 분류코드와 항목값을 받아 고시 선택란과 표시된 입력란을 채운다.
def fill_gosi(driver, gosi_code, gosi_items, log_func=None):
    """상품정보제공고시 선택 및 항목 입력."""
    # 1. 분류코드가 비어 있으면 처리를 끝낸다.
    if not gosi_code:
        return
    try:
        sel = driver.find_element(By.ID, "addInfoProductInfoNotice")
        Select(sel).select_by_value(str(gosi_code))
        _log(f"  [상품정보고시] 분류={gosi_code}", log_func)
        _accept_alert(driver, log_func)
        time.sleep(1.5)  # AJAX 로드 대기
    except Exception as e:
        _log(f"  [상품정보고시] 선택 실패: {e}", log_func)
        return

    # 항목 입력
    try:
        # 2. 고시 분류 변경 후 나타난 항목 입력란을 순서대로 채운다.
        inputs = driver.find_elements(By.NAME, "prdInfoSubmitInput")
        for i, val in enumerate(gosi_items):
            if i >= len(inputs):
                break
            if not val or val in ("", "None"):
                continue
            try:
                if not inputs[i].get_attribute("disabled"):
                    driver.execute_script("arguments[0].value = arguments[1];", inputs[i], str(val))
            except Exception:
                pass
        _log(f"  [상품정보고시] {len(gosi_items)}개 항목 입력", log_func)
    except Exception as e:
        _log(f"  [상품정보고시] 항목 입력 실패: {e}", log_func)


# 브라우저·편집기 ID·HTML을 받아 CKEditor에 입력한 스크립트 실행 결과를 반환한다.
def _inject_ckeditor(driver, textarea_id, html_content, log_func=None):
    """지정된 textarea id에 연결된 CKEditor 5 인스턴스에 HTML 주입."""
    # 1. 대상 편집기와 HTML을 브라우저 스크립트에 전달한다.
    # 편집기 인스턴스가 없으면 위치 기반 탐색을 시도하고 스크립트 결과 문자열을 반환한다.
    result = driver.execute_script("""
        try {
            var textarea = document.getElementById(arguments[0]);
            if (!textarea) return 'no_textarea';
            // CKEditor 5는 textarea 다음 형제 .ck-editor 안의 .ck-editor__editable에 연결됨
            var container = textarea.closest('.ckeditor-conatainer') || textarea.parentElement;
            var editable = container ? container.querySelector('.ck-editor__editable') : null;
            if (editable && editable.ckeditorInstance) {
                editable.ckeditorInstance.setData(arguments[1]);
                return 'ok';
            }
            // 폴백: 전체에서 순서로 찾기
            var all = document.querySelectorAll('.ck-editor__editable');
            var idx = arguments[2];
            if (all[idx] && all[idx].ckeditorInstance) {
                all[idx].ckeditorInstance.setData(arguments[1]);
                return 'ok_fallback';
            }
            return 'no_editor';
        } catch(e) { return 'error:' + e.message; }
    """, textarea_id, html_content, 0 if textarea_id == "ckEditorObject1" else 1)
    return result


# 웹·모바일 이미지 값을 받아 각각의 상품상세 편집기에 이미지 HTML을 입력한다.
def fill_web_content(driver, web_img, mob_img, img_base_path, log_func=None):
    """웹/모바일 상품상세: CKEditor 5 (#ckEditorObject1, #ckEditorObject2)에 이미지 HTML 주입."""
    # 1. 이미지 값을 HTML로 감싸는 보조 함수를 준비한다.
    # 이미지 파일명을 받아 이미지 태그를 포함한 HTML 또는 None을 반환한다.
    def _make_html(filename):
        # 1. 빈 값은 제외하고 이미지 경로를 태그에 넣는다.
        if not filename or filename in ("", "None", "nan"):
            return None
        return f'<p><img src="{filename}" style="max-width:100%;"></p>'

    # 2. 웹 상세 이미지를 첫 번째 편집기에 입력한다.
    if web_img and web_img not in ("", "None", "nan"):
        html = _make_html(web_img)
        try:
            result = _inject_ckeditor(driver, "ckEditorObject1", html, log_func)
            _log(f"  [웹상세] CKEditor 주입: {result}", log_func)
        except Exception as e:
            _log(f"  [웹상세] CKEditor 실패: {e}", log_func)

    # 3. 모바일 상세 이미지를 두 번째 편집기에 입력한다.
    if mob_img and mob_img not in ("", "None", "nan"):
        html = _make_html(mob_img)
        try:
            result = _inject_ckeditor(driver, "ckEditorObject2", html, log_func)
            _log(f"  [모바일상세] CKEditor 주입: {result}", log_func)
        except Exception as e:
            _log(f"  [모바일상세] CKEditor 실패: {e}", log_func)


# 브라우저와 상품 입력 사전을 받아 각 필드를 채우고 진행 상태를 알린다.
def fill_product(driver, data, mall_config=None, log_func=None, step_callback=None):
    """베네피아 상품 등록 폼 전체 입력."""
    # 1. 로그와 필드별 상태 알림 함수를 준비한다.
    L = log_func
    SC = step_callback
    # 이미지 기본 경로와 분류표 경로는 선택한 판매처 설정에서 가져온다.
    img_base = mall_config.get("img_base_path", "") if mall_config else ""

    # 1. 카테고리
    _step(SC, "category", "running")
    try:
        # 분류코드 → 분류표 경로 → 화면 선택 값 순서로 연결한다.
        fill_category(driver, data["category_code"], (mall_config or {}).get("category_catalog"), L)
        _step(SC, "category", "ok")
    except Exception as e:
        _log(f"  [카테고리 오류] {e}", L)
        _step(SC, "category", "error")

    # 2. 상품종류 (일반/화끈딜)
    try:
        radio = driver.find_element(By.CSS_SELECTOR, f"input[name='prdTypCd'][value='{data['prdTypCd']}']")
        driver.execute_script("arguments[0].click();", radio)
    except Exception:
        pass

    # 3. 상품명
    _step(SC, "title", "running")
    try:
        _type_field(driver, "prdNm", data["prdNm"], L)
        _log(f"  [상품명] {data['prdNm'][:50]}", L)
        _step(SC, "title", "ok")
    except Exception as e:
        _step(SC, "title", "error")

    # 4. 제조사
    _step(SC, "maker", "running")
    try:
        _type_field(driver, "manufr", data["manufr"], L)
        _step(SC, "maker", "ok")
    except Exception as e:
        _step(SC, "maker", "error")

    # 5. 모델명
    _type_field(driver, "modelNm", data["modelNm"], L)

    # 6. 원산지
    _step(SC, "origin", "running")
    try:
        _type_field(driver, "orgPlc", data["orgPlc"], L)
        _type_field(driver, "orgPlcDtl", data["orgPlcDtl"], L)
        _log(f"  [원산지] {data['orgPlc']}", L)
        _step(SC, "origin", "ok")
    except Exception as e:
        _step(SC, "origin", "error")

    # 7. 가격 (원가/소비자가/판매가)
    _step(SC, "price", "running")
    try:
        # 원가·소비자가격·판매가격은 각각 다른 입력란에 전달한다.
        _type_field(driver, "purcOrgnPrc", data["purcOrgnPrc"], L)
        _type_field(driver, "dispPrc",     data["dispPrc"],     L)
        _type_field(driver, "salePrc",     data["salePrc"],     L)
        _log(f"  [가격] 원가={data['purcOrgnPrc']} 소비자={data['dispPrc']} 판매={data['salePrc']}", L)
        _step(SC, "price", "ok")
    except Exception as e:
        _step(SC, "price", "error")

    # 8. 과세기준
    try:
        _select_by_value(driver, "taxPtrnCd", data["taxPtrnCd"], L)
    except Exception:
        pass

    # 9. 재고
    _step(SC, "stock", "running")
    try:
        _type_field(driver, "dispPrdTotQty", data["dispPrdTotQty"], L)
        _step(SC, "stock", "ok")
    except Exception as e:
        _step(SC, "stock", "error")

    # 10. 매출유형 / 담당MD
    try:
        _select_by_value(driver, "salesPtrnCd", data["salesPtrnCd"], L)
        # 담당MD 값이 있는 경우에만 해당 선택란을 지정한다.
        if data["dutyMdId"]:
            _select_by_value(driver, "dutyMdId", data["dutyMdId"], L)
    except Exception:
        pass

    # 11. 판매기간
    _step(SC, "salesPeriod", "running")
    try:
        fill_sale_period(driver, data["dispSaleFrDt"], data["dispSaleToDt"], L)
        _step(SC, "salesPeriod", "ok")
    except Exception as e:
        _step(SC, "salesPeriod", "error")

    # 12. 검색허용여부 / 검색키워드
    try:
        _select_by_value(driver, "srchAbleYn", data["srchAbleYn"], L)
        fill_keywords(driver, data["keywords"], L)
    except Exception:
        pass

    # 13. 주문신청방식
    try:
        _select_by_value(driver, "shcrtAbleYn", data["shcrtAbleYn"], L)
    except Exception:
        pass

    # 14. 배송
    _step(SC, "delivery", "running")
    try:
        fill_delivery(
            driver,
            data["delryFeeSetCd"],
            data["deliveryFee"],
            data["useIsland"],
            data["jejuDlvCst"],
            data["islandDlvCst"],
            L,
        )
        _step(SC, "delivery", "ok")
    except Exception as e:
        _log(f"  [배송 오류] {e}", L)
        _step(SC, "delivery", "error")

    # 15. 반품배송비 / 반품안내
    _step(SC, "return", "running")
    try:
        _type_field(driver, "retunDelryFee", data["retunDelryFee"], L)
        if data["rtnGdExchDesc"]:
            ta = driver.find_element(By.ID, "rtnGdExchDesc")
            ta.clear()
            ta.send_keys(data["rtnGdExchDesc"])
        _step(SC, "return", "ok")
    except Exception as e:
        _step(SC, "return", "error")

    # 16. 기본 이미지
    _step(SC, "image", "running")
    try:
        # 기본 이미지는 로컬 파일 경로를 업로드 입력란에 넘긴다.
        fill_image(driver, "img_file1", data["imgMainFile"], img_base, L)
        _step(SC, "image", "ok")
    except Exception as e:
        _step(SC, "image", "error")

    # 17. 모바일 Main 이미지
    _step(SC, "mobImage", "running")
    try:
        fill_image(driver, "img_file16", data["imgMobFile"], img_base, L)
        _step(SC, "mobImage", "ok")
    except Exception as e:
        _step(SC, "mobImage", "error")

    # 18. 웹/모바일 상품상세 (CKEditor)
    _step(SC, "content", "running")
    try:
        # 웹·모바일 상세는 이미지 값을 HTML로 감싸 편집기에 전달한다.
        fill_web_content(driver, data["webDetailImg"], data["mobDetailImg"], img_base, L)
        _step(SC, "content", "ok")
    except Exception as e:
        _step(SC, "content", "error")

    # 19. 상품정보제공고시
    _step(SC, "gosi", "running")
    try:
        fill_gosi(driver, data["gosiCode"], data["gosiItems"], L)
        _step(SC, "gosi", "ok")
    except Exception as e:
        _log(f"  [상품정보고시 오류] {e}", L)
        _step(SC, "gosi", "error")

    _log("  ✅ 전체 필드 입력 완료", L)


# 등록 스크립트를 실행하고 예외가 없으면 True, 예외가 나면 False를 반환한다.
def click_submit(driver, log_func=None):
    """등록 버튼 클릭 (insertSubmit() 호출)."""
    # 1. 판매처의 insertSubmit 함수를 호출한다.
    try:
        # 이 반환값은 서버의 등록 결과를 별도로 조회한 결과가 아니라 스크립트 실행의 예외 여부이다.
        driver.execute_script("insertSubmit();")
        time.sleep(1)
        # 2. 알림창을 수락하고 화면 처리 대기 후 실행 결과를 반환한다.
        _accept_alert(driver, log_func)
        _log("  [등록] insertSubmit() 실행", log_func)
        time.sleep(3)
        return True
    except Exception as e:
        _log(f"  [등록 실패] {e}", log_func)
        return False
