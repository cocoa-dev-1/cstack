# 웹 앱 테스트

## 준비

- 정적 HTML이면 서버 없이 `file:///절대/경로/index.html`로 열어도 되지만, fetch·모듈 import가 있으면 `python -m http.server 8000`을 `app_process.py`로 띄운다.
- Playwright(Python)가 없으면 프로젝트 의존성에 넣지 말고 사용자 영역에 설치한다.
  ```bash
  python -m pip install --user playwright
  python -m playwright install chromium
  ```
  프로젝트에 이미 `@playwright/test`가 있으면 Node 쪽을 써도 된다. 원칙은 같다.

## 첫인상 확인과 base/head 비교

시나리오에 들어가기 전에 PR이 건드린 페이지를 데스크톱과 모바일 폭으로 한 번씩 찍어 본다. 빈 화면, 레이아웃 붕괴, 콘솔 에러를 가장 싸게 잡는 방법이다.

```bash
python <skill>/scripts/qa_web.py snap http://localhost:5173 "" settings --out qa-reports/<run>
```

화면이 바뀐 PR이면 base와 head를 같은 경로, 같은 폭으로 나란히 찍는다. head에서만 생긴 콘솔 에러도 함께 출력된다.

```bash
python <skill>/scripts/qa_web.py compare http://localhost:5174 http://localhost:5173 "" settings --out qa-reports/<run>
```

경로는 앞의 `/` 없이 쓴다(`""`가 루트). Windows의 Git Bash는 `/settings`를 `C:/Program Files/Git/settings`로 바꿔 버린다. 찍힌 PNG는 반드시 Read로 열어서 본다.

## 시나리오 스크립트

시나리오는 `qa-reports/<run>/scripts/` 아래에 파이썬 파일로 쓰고 실행한다. 이 파일이 그대로 재현 수단이 된다.

```python
import sys
sys.path.insert(0, r"<skill>/scripts")
from qa_web import Evidence, open_browser
from playwright.sync_api import expect

RUN = "qa-reports/20261204-1530-login-flow"

with open_browser(headless=True) as (browser, page):
    ev = Evidence(page, RUN)

    page.goto("http://localhost:5173/login")
    expect(page.get_by_role("heading", name="로그인")).to_be_visible()
    ev.shot("login-initial")

    page.get_by_role("button", name="로그인").click()
    expect(page.get_by_text("이메일을 입력하세요")).to_be_visible()
    ev.shot("login-empty-submit")
    print("problems:", ev.new_problems())

    page.get_by_label("이메일").fill("qa@example.com")
    page.get_by_label("비밀번호").fill("test-password")
    page.get_by_role("button", name="로그인").click()
    expect(page).to_have_url("http://localhost:5173/dashboard")
    ev.shot("login-success")
    print("problems:", ev.new_problems())

    ev.save_logs()
```

- 단계마다 `ev.shot()`과 `ev.new_problems()`를 부르면 "이 행동 이후 새로 생긴 콘솔 에러·네트워크 실패"를 단계별로 알 수 있다.
- `expect(...)`가 실패하면 예외로 스크립트가 멈춘다. 실패 시점 화면을 남기려면 단계를 `try/except`로 감싸고 except에서 `ev.shot("<step>-failed")`를 찍은 뒤 다음 시나리오로 넘어간다. 하나가 실패했다고 나머지 시나리오를 못 보는 것은 손해다.
- 스크립트 실행이 끝나면 찍힌 스크린샷을 순서대로 Read로 열어 본다. `expect` 통과는 "그 요소가 있다"는 뜻일 뿐, 화면이 제대로 보인다는 뜻은 아니다.

## UI로 만들기 어려운 실패 상황

PR이 에러 처리, 로딩 상태, 재시도 같은 코드를 추가하거나 바꿨는데 실제 서버로는 그 상황을 만들 수 없다면, 네트워크 응답을 가로채 만든다. 사람 QA가 개발자 도구로 네트워크를 끊어 보는 것과 같은 일이다.

```python
page.route("**/api/signup", lambda route: route.fulfill(status=500, json={"error": "server down"}))
page.get_by_role("button", name="가입하기").click()
ev.shot("s4-server-500")
page.unroute("**/api/signup")
```

가짜 응답으로 확인한 결과는 결과에 "응답을 가로채서 확인"이라고 밝힌다. 실제 서버를 통한 확인과 구분해야 한다.

## 요소 찾는 순서

사람이 화면을 보고 찾는 방식에 가까운 것부터 쓴다.

1. `get_by_role("button", name="저장")` — 역할과 보이는 이름
2. `get_by_label("이메일")` — 입력창의 라벨
3. `get_by_placeholder(...)`, `get_by_text(...)`
4. `get_by_test_id(...)` — 프로젝트가 test id를 쓰고 있을 때
5. CSS·XPath 셀렉터 — 최후 수단. 썼다면 왜 앞의 방법으로 안 됐는지 결과에 적는다(접근성 문제일 수 있다).

## 기다리기

- `expect(locator).to_be_visible()`, `to_have_text()`, `to_have_url()`은 자동으로 기다린다.
- 스피너가 사라지길 기다릴 때는 `expect(page.get_by_role("progressbar")).to_be_hidden()`.
- `page.wait_for_timeout()`은 애니메이션 끝을 기다리는 것처럼 눈에 보이는 신호가 정말 없을 때만, 짧게 쓴다.

## 사람이 자주 하는 행동

변경 내용과 관련된 것만 골라 넣는다.

- 빈 값, 너무 긴 값, 이모지·한글, 앞뒤 공백 입력
- 제출 버튼 빠르게 두 번 클릭 (`click(click_count=2)` 또는 두 번 호출) → 요청이 두 번 가는지 `ev.network_failures`와 서버 로그로 확인
- 새로고침(`page.reload()`) 후 상태 유지 여부, 뒤로 가기(`page.go_back()`)
- 모바일 폭(`page.set_viewport_size({"width": 390, "height": 844})`)에서 메뉴·모달·테이블
- 키보드만으로 조작(`page.keyboard.press("Tab")`, `Enter`)

## 실제 크롬이 필요할 때

로그인 세션이 이미 있는 사용자의 크롬, 확장 프로그램, 실제 브라우저 프로필이 필요하면 claude-in-chrome을 쓴다. 쓰기 전에 `claude-in-chrome` 스킬을 먼저 불러 그 지침을 따른다. 이 경우에도 단계마다 스크린샷을 찍어 `screenshots/`에 같은 번호 규칙으로 저장하고, 콘솔 메시지는 `read_console_messages`로 확인한다. 다만 재현용 스크립트가 남지 않으므로 결과의 "테스트 환경"에 사람이 따라 할 수 있는 단계를 글로 적는다.

## 웹 게임·캔버스

캔버스 안의 요소는 role이나 text로 잡을 수 없다. 캔버스 위치를 `locator("canvas").bounding_box()`로 구한 뒤 그 기준 좌표로 `page.mouse.click(x, y)`, 키 입력은 `page.keyboard.press("ArrowRight")`·`page.keyboard.down/up`으로 한다. 동작 확인은 전후 스크린샷 비교와, 게임이 노출하는 상태(`page.evaluate("window.game?.state")` 같은 디버그 훅이 있으면)로 한다.
