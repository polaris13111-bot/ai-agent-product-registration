# 비즈마켓 자동 입력 모듈의 판매처 설정을 읽고 저장한다.
# 모듈 옆 malls.json 또는 지정한 설정 경로를 사용하며 실행자가 준비한 설정을 호출부에 전달한다.
"""
mall_login.py – 멀티몰 로그인 모듈

지원 몰:
  - 비즈마켓 (비즈_메리츠, 비즈_넥센) : (판매처 관리자 주소 — 공개본에서 지움)
  - 한타_온라인                        : (판매처 관리자 주소 — 공개본에서 지움)
  - 한타_판촉몰                        : (판매처 관리자 주소 — 공개본에서 지움)

로그인 폼 분석 결과 3개 도메인 모두 동일한 셀렉터를 사용:
  - 아이디  : input[name="id"]
  - 비밀번호 : input[name="pass"]
  - 로그인 버튼 : input[type="image"]   (alt="login" 또는 alt="로그인")
  - 오류 감지 : JS alert → selenium Alert 처리
"""

import json
import os
import time

from selenium.webdriver.common.by import By
from selenium.common.exceptions import NoAlertPresentException, TimeoutException
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

# 실제 계정·접속 설정은 별도로 준비할 malls.json에서 읽는다.
MALLS_JSON = os.path.join(os.path.dirname(os.path.abspath(__file__)), "malls.json")


# ── 설정 파일 입출력 ─────────────────────────────────────────

# 설정 파일 경로를 받아 판매처 설정 목록을 반환하며 파일이 없으면 오류를 낸다.
def load_malls(json_path=None):
    """malls.json 을 읽어 몰 설정 리스트 반환.

    Returns:
        list[dict]: 몰 설정 딕셔너리 목록
    """
    # 1. 지정 경로 또는 모듈 옆 malls.json을 찾는다.
    path = json_path or MALLS_JSON
    if not os.path.exists(path):
        raise FileNotFoundError(f"malls.json 파일을 찾을 수 없습니다: {path}")
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# 판매처 설정 목록과 경로를 받아 한글을 유지한 JSON 파일로 저장한다.
def save_malls(malls, json_path=None):
    """몰 설정 리스트를 malls.json 에 저장."""
    # 1. 지정 경로 또는 기본 설정 파일에 기록한다.
    path = json_path or MALLS_JSON
    with open(path, "w", encoding="utf-8") as f:
        json.dump(malls, f, ensure_ascii=False, indent=2)


# 판매처 ID와 설정 경로를 받아 일치하는 설정 사전 또는 None을 반환한다.
def get_mall_by_id(mall_id, json_path=None):
    """mall_id 로 특정 몰 설정 반환. 없으면 None."""
    # 1. 설정 목록에서 ID가 같은 항목을 찾는다.
    malls = load_malls(json_path)
    for m in malls:
        if m["id"] == mall_id:
            return m
    return None


# ── 로그인 로직 ─────────────────────────────────────────────

# 브라우저와 판매처 설정을 받아 로그인 폼을 채우고 제출 시도 성공 여부를 반환한다.
def perform_login(driver, mall_config: dict, log_func=print) -> bool:
    """공통 로그인 수행.

    3개 도메인 모두 동일한 폼 구조:
      - input[name="id"]   → 아이디
      - input[name="pass"] → 비밀번호
      - input[type="image"] → 로그인 버튼 (이미지 버튼)

    Args:
        driver       : Selenium WebDriver 인스턴스
        mall_config  : malls.json 에서 불러온 단일 몰 dict
        log_func     : 로그 출력 콜백 (기본 print)

    Returns:
        bool: 로그인 폼 제출 성공 여부 (페이지 이동 성공 ≠ 로그인 성공)
    """
    # 1. 설정에서 로그인 주소와 입력값을 읽는다.
    login_url = mall_config["login_url"]
    login_id  = mall_config["login_id"]
    login_pw  = mall_config["login_pw"]
    mall_name = mall_config["name"]

    log_func(f"[로그인] {mall_name} → {login_url}")

    # 2. 로그인 페이지를 연 뒤 ID와 비밀번호 입력란을 채운다.
    try:
        driver.get(login_url)
        time.sleep(1.2)     # 페이지 렌더링 대기

        # 아이디 입력
        id_el = driver.find_element(By.NAME, "id")
        id_el.clear()
        id_el.send_keys(login_id)

        # 비밀번호 입력
        pw_el = driver.find_element(By.NAME, "pass")
        pw_el.clear()
        pw_el.send_keys(login_pw)

        # 로그인 버튼 클릭 (이미지 버튼 – alt 무관하게 첫 번째 선택)
        # 3. 로그인 단추를 누른다. 여기의 참 반환은 폼 제출 시도의 성공만 뜻한다.
        login_btn = driver.find_element(By.CSS_SELECTOR, "input[type='image']")
        login_btn.click()

        log_func(f"[로그인] 폼 제출 완료 (ID={login_id})")
        return True

    except Exception as e:
        log_func(f"[로그인] 폼 제출 실패: {e}")
        return False


# 브라우저·판매처 설정·대기 시간을 받아 로그인 주소 이탈 여부를 참·거짓으로 반환한다.
def wait_for_login(driver, mall_config: dict, timeout: int = 30, log_func=print) -> bool:
    """로그인 성공 여부를 URL 변화로 감시.

    login.asp 또는 login_SCM.asp 가 URL 에서 사라지면 성공으로 판단.

    Args:
        driver      : Selenium WebDriver
        mall_config : 단일 몰 dict
        timeout     : 최대 대기 시간(초), 기본 30초
        log_func    : 로그 콜백

    Returns:
        bool: 로그인 성공 True / 타임아웃 False
    """
    # 1. 최대 대기 시간을 정하고 현재 주소 변화를 관찰한다.
    login_url = mall_config["login_url"]

    # 로그인 페이지 URL 키워드 (login.asp 또는 login_SCM.asp 공통)
    login_keyword = "login"

    log_func(f"[로그인 감시] URL 변화 대기...")
    deadline = time.time() + timeout
    # 2. 제한 시간 동안 주소에 login이 남아 있는지 주기적으로 확인한다.
    while time.time() < deadline:
        time.sleep(0.5)
        try:
            current = driver.current_url
            if login_keyword not in current.lower():
                log_func(f"[로그인 감시] ✅ 로그인 성공! 이동된 URL: {current}")
                return True
        except Exception:
            break  # 드라이버 예외 → 종료

    log_func(f"[로그인 감시] ⚠️ 타임아웃 ({timeout}초). 로그인 실패 또는 수동 필요.")
    return False


# 브라우저의 알림창을 수락하고 알림 문구 또는 None을 반환한다.
def dismiss_alert_if_present(driver, log_func=print) -> str | None:
    """로그인 실패 alert 자동 수락.

    Returns:
        str | None: alert 텍스트 (없으면 None)
    """
    # 1. 현재 열린 알림창을 찾아 내용을 읽는다.
    try:
        alert = driver.switch_to.alert
        text = alert.text
        alert.accept()
        log_func(f"[알림] alert 수락: {text}")
        return text
    except NoAlertPresentException:
        return None


# ── 통합 흐름 ────────────────────────────────────────────────

# 브라우저와 판매처 설정으로 폼 제출·알림 확인·주소 감시를 연결해 결과를 반환한다.
def login_to_mall(driver, mall_config: dict, log_func=print) -> bool:
    """로그인 + 완료 감시 통합 함수.

    1. 폼 제출
    2. alert 확인 (아이디/비밀번호 오류 등)
    3. URL 변화 감시 → 성공 여부 반환

    Returns:
        bool: 최종 로그인 성공 여부
    """
    # 1. 로그인 폼 제출이 실패하면 즉시 거짓을 반환한다.
    # 폼 제출 → 알림 확인 → 주소 변화 감시 순서로 로그인 과정을 연결한다.
    ok = perform_login(driver, mall_config, log_func)
    if not ok:
        return False

    # 로그인 실패 alert 처리 (예: "아이디를 확인해 주세요.")
    # 2. 제출 직후 오류 알림이 나타나면 수락하고 실패로 반환한다.
    time.sleep(0.5)
    alert_text = dismiss_alert_if_present(driver, log_func)
    if alert_text:
        log_func(f"[로그인 실패] 서버 응답: {alert_text}")
        return False

    # 3. 알림이 없으면 로그인 페이지 이탈 여부를 기다린다.
    return wait_for_login(driver, mall_config, log_func=log_func)


# ── 테스트 ───────────────────────────────────────────────────

if __name__ == "__main__":
    from selenium import webdriver
    from selenium.webdriver.chrome.options import Options

    malls = load_malls()
    print(f"[테스트] 로드된 몰 목록: {[m['name'] for m in malls]}")

    # 첫 번째 몰로 로그인 테스트
    test_mall = malls[0]
    print(f"\n[테스트] '{test_mall['name']}' 로그인 시도...")

    options = Options()
    options.add_experimental_option("excludeSwitches", ["enable-automation"])
    driver = webdriver.Chrome(options=options)
    driver.maximize_window()

    success = login_to_mall(driver, test_mall)
    print(f"\n[결과] 로그인 {'성공 ✅' if success else '실패 ❌'}")

    input("Enter 입력 시 브라우저 종료...")
    driver.quit()
