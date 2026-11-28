# 비즈마켓 자동 입력 모듈에서 상품 이미지 주소를 업로드용 파일로 바꾼다.
# 이미지를 임시 폴더에 내려받아 절대 경로를 반환하고 종료 시 임시 파일을 정리한다.
import os
import requests
import uuid


# 이미지는 이 모듈 옆 temp_images에 저장하며 UUID 파일명으로 구분한다.
TEMP_DIR = os.path.join(os.path.dirname(__file__), "temp_images")


# 이미지 다운로드에 사용할 모듈 내 임시 폴더를 준비한다.
def ensure_temp_dir():
    # 1. 폴더가 없을 때 생성한다.
    os.makedirs(TEMP_DIR, exist_ok=True)


# 이미지 주소를 받아 임시 파일로 저장하고 절대 경로 또는 None을 반환한다.
def download_image(url):
    """URL에서 이미지를 다운로드하여 임시 파일 경로 반환.

    Returns:
        str: 다운로드된 파일의 절대 경로. 실패 시 None.
    """
    # 1. 비어 있거나 없는 주소인지 확인한다.
    if not url or url == "None":
        return None

    ensure_temp_dir()

    # URL에서 확장자 추출
    # 2. 주소에 PNG·GIF가 있으면 해당 확장자를 쓰고 나머지는 JPG를 사용한다.
    ext = ".jpg"
    if ".png" in url.lower():
        ext = ".png"
    elif ".gif" in url.lower():
        ext = ".gif"

    # 3. 고유 파일명을 정하고 응답 데이터를 바이너리 파일로 저장한다.
    filename = f"{uuid.uuid4().hex}{ext}"
    filepath = os.path.join(TEMP_DIR, filename)

    try:
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        with open(filepath, "wb") as f:
            f.write(resp.content)
        # 4. 업로드 입력란에 넘길 절대 경로를 반환한다.
        return os.path.abspath(filepath)
    except Exception as e:
        print(f"[이미지 다운로드 실패] {url}: {e}")
        return None


# 임시 이미지 폴더 안의 파일을 읽어 다운로드 파일을 정리한다.
def cleanup_temp():
    """임시 이미지 폴더 내 파일 전체 삭제."""
    # 1. 임시 폴더가 있을 때만 파일을 순회한다.
    if os.path.exists(TEMP_DIR):
        for f in os.listdir(TEMP_DIR):
            try:
                os.remove(os.path.join(TEMP_DIR, f))
            except Exception:
                pass
