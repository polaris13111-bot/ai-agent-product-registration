# AI 에이전트 기반 상품등록 시스템 — 소스코드

학위논문 「AI 기반 상품 자동분류 및 등록 자동화를 통한 유통기업의 상품관리 효율화」에서 설명하는 시스템의 소스코드입니다. 시스템은 상품 정보와 분류표를 읽어 분류코드를 선택하는 분류 에이전트, 분류 결과를 판매처의 등록 양식으로 바꾸는 양식 변환 모듈, 등록 양식의 상품을 판매처 화면에 입력하는 자동 입력 모듈로 구성됩니다. 비교 실험에 사용하는 하향식 방식(그룹 2)의 코드와 분류 에이전트 프롬프트 원문도 함께 수록했습니다.

## 폴더 구성

| 폴더 | 논문에서의 이름 | 하는 일 | 주요 파일 |
|---|---|---|---|
| `분류에이전트/` | 분류 에이전트 | 상품 정보와 분류표에서 후보를 찾고 AI의 선택을 검증하여 결과 엑셀과 선택 기록을 생성 | `app.py`, `core/pipeline.py`, `core/methods/retrieval.py`, `core/methods/category_tree.py` |
| `양식변환/베네피아/` | 양식 변환 모듈 | 원본 상품과 분류 결과를 베네피아의 65열 등록 양식으로 변환 | `app_benepia.py`, `pipelines/benepia/mapper.py`, `pipelines/benepia/headers.py` |
| `양식변환/비즈마켓/` | 양식 변환 모듈 | 원본 상품과 분류 결과를 비즈마켓의 39열 등록 양식으로 변환 | `app.py`, `pipelines/generic/mapper.py`, `core/saver.py` |
| `자동입력/베네피아/` | 자동 입력 모듈 | 등록 양식을 읽고 분류표의 경로를 확인하여 상품별 화면 입력과 등록을 반복 | `main.py`, `excel_reader.py`, `form_filler.py` |
| `자동입력/비즈마켓/` | 자동 입력 모듈 | 판매처별 분류코드를 화면 경로로 바꾸어 상품별 입력과 등록을 반복 | `main.py`, `excel_reader.py`, `form_filler.py`, `category_biz.py` |
| `하향식방식_비교실행/` | 비교 실험의 하향식 방식(그룹 2) | 같은 상품과 분류표에서 상위 분류부터 한 경로를 선택하는 `1way`를 실행하고 `2way`와 비교 | `compare.py`, `core/methods/category_tree.py`, `core/methods/tree.py` |
| `분류에이전트_프롬프트.md` | 분류 에이전트 프롬프트 원문 | 분류 에이전트에 부여한 작업 지침의 원문을 제공 | `분류에이전트_프롬프트.md` |

## 논문 본문과 코드의 연결

논문 3장의 분류 에이전트, 양식 변환 모듈, 자동 입력 모듈 설명에 나오는 다섯 처리 흐름은 다음 코드에 대응합니다.

| 논문에서 설명하는 처리 | 파일·함수 | 코드에서 확인할 내용 |
|---|---|---|
| ① 분류표 전체 검색의 낱말 처리와 점수 계산: IDF 기반 상품 유사도 매칭 | [분류에이전트/core/methods/retrieval.py](분류에이전트/core/methods/retrieval.py)의 `_features()`, `_idf()`, `_score()`, `Retrieval._rank()` | 유니코드·대소문자 정규화, 포장·수량 표현 제외, 동의어·재질·두 글자 조각 추출, IDF 가중치 및 끝 분류명·상위 분류명 점수 계산 |
| ② 후보 합치기와 최종 선택 요청 | [분류에이전트/core/methods/retrieval.py](분류에이전트/core/methods/retrieval.py)의 `Retrieval.walk()` → [category_tree.py](분류에이전트/core/methods/category_tree.py)의 `classify()`, `_rank()` | 큰 분류표에서 가지 탐색 후보와 전체 검색 후보를 행번호 기준으로 합친 뒤 `retrieval_final` 선택 요청을 모델에 전달. 작은 분류표는 전체 후보를 제시 |
| ③ AI가 고른 항목이 제시한 후보에 있는지 확인 | [분류에이전트/core/methods/category_tree.py](분류에이전트/core/methods/category_tree.py)의 `_advance()` | 응답 후보 ID를 실제 위치로 변환하고 선택 개수·정수 타입·후보 범위·중복을 검사한 뒤 검증된 후보만 탐색기에 전달 |
| ④ 비즈마켓 등록 양식의 한 행을 만드는 규칙 | [양식변환/비즈마켓/pipelines/generic/mapper.py](양식변환/비즈마켓/pipelines/generic/mapper.py)의 `build_row_values()` | `원본행`으로 원본 상품을 찾고 분류코드·가격 열 설정·옵션·상세설명·정보고시를 `HEADERS` 순서에 배치 |
| ⑤ 자동 입력에서 한 상품을 입력하고 다음 상품으로 넘어가는 반복 | [자동입력/베네피아/main.py](자동입력/베네피아/main.py), [자동입력/비즈마켓/main.py](자동입력/비즈마켓/main.py)의 `App._auto_worker()` | `parse_product()` → `fill_product()` → `click_submit()` → 결과 기록 → 상품 위치 증가 → `App._goto_next_page()` 순으로 진행하며 중지·입력 오류를 구분 |

분류 결과의 `원본행`은 양식 변환 모듈이 원본 상품을 다시 찾는 연결 값입니다. 양식 변환 모듈의 `HEADERS`와 자동 입력 모듈의 `parse_product()`는 등록 엑셀의 열 이름으로 연결됩니다. 후보 비교 알고리즘은 AI가 새 분류코드를 생성하게 하지 않고, 검증된 후보가 가리키는 원본 분류표 행의 분류코드를 사용합니다.

## 실행 환경

Python 3.11을 기준으로 작성했습니다. 각 프로그램은 해당 폴더를 작업 디렉터리로 하여 `app.py`, `app_benepia.py` 또는 `main.py`를 실행하는 구조입니다. 비교 실험의 명령행 진입점은 `compare.py`입니다.

저장소에 포함된 의존성 목록의 위치는 다음과 같습니다.

| 구성요소 | requirements.txt 위치 |
|---|---|
| 분류 에이전트 | `분류에이전트/requirements.txt` |
| 비즈마켓 양식 변환 모듈 | `양식변환/비즈마켓/requirements.txt` |
| 베네피아 자동 입력 모듈 | `자동입력/베네피아/requirements.txt` |
| 비즈마켓 자동 입력 모듈 | `자동입력/비즈마켓/requirements.txt` |
| 하향식 방식 비교 실행 | `하향식방식_비교실행/requirements.txt` |

베네피아 양식 변환 폴더에는 별도의 `requirements.txt`가 없습니다. 해당 코드는 `pandas`, `openpyxl`, `Pillow`를 사용하며, XLS 저장 경로는 `pywin32`와 설치된 Microsoft Excel을 사용합니다. 비즈마켓 자동 입력 코드는 해당 목록 외에도 `pandas`를 가져오며, XLS 읽기에는 `xlrd`를 사용합니다. 기존 의존성 파일은 원본 그대로 수록했습니다.

화면은 Tkinter를 사용합니다. 자동 입력은 Selenium과 Chrome을 사용하며, Excel COM을 통한 XLS 저장은 Windows와 Microsoft Excel이 있는 환경을 전제로 합니다. 상품 원본 파일, 실행용 엑셀·CSV 분류표, 판매처별 `malls.json`, 업로드할 이미지 등은 실행 환경에 맞게 별도로 준비해야 합니다.

AI API 키는 코드에 직접 넣지 않고 환경변수 `OPENAI_API_KEY`·`GEMINI_API_KEY`로만 읽습니다. 기본 모델 `gpt-6.2-sol`은 `core/sol_transport.py`에서 설치된 Codex CLI를 호출하므로 별도의 CLI 설치·인증 환경이 필요합니다. 다른 지원 모델은 `core/model_transport.py`에서 모델 이름에 따라 OpenAI 또는 Gemini API 호출로 연결됩니다.

## 공개 범위 안내

계정·비밀번호·접속 주소 같은 비밀값을 제거한 논문 공유본을 기준으로 소스코드를 수록했으며, 실제 계정과 접속 정보를 담는 `malls.json`은 포함하지 않았습니다.

판매처 사이트에 실제로 상품을 입력하려면 각자의 판매처 계정이 필요합니다.

원본 커밋 `7e5628d`의 기존 코드에는 한국어 전체 줄 주석만 추가했습니다. 기존 실행문·문자열·설정 파일·의존성 목록은 변경하지 않았습니다. 이 저장소는 논문 3장과 참고문헌에서 저장소 링크로 참조하기 위한 소스코드 공개본입니다.

`분류에이전트_프롬프트.md`에 적힌 파일의 줄 번호는 원본 커밋 기준이며, 주석이 추가된 현재 파일에서는 위치가 달라집니다.
