# CLI, TUI, API 서버 테스트

화면이 없는 대상도 원칙은 같다. 사용자가 실제로 칠 명령을 그대로 치고, 사용자가 보게 될 출력을 그대로 남긴다. 여기서는 "스크린샷" 대신 **출력 기록**이 증거다.

## CLI

- README나 `--help`에 나온 사용 예를 그대로 실행한다. 사용자는 문서를 보고 따라 하기 때문이다. 문서대로 안 되면 그것도 발견 사항이다.
- 명령마다 명령줄, 종료 코드, stdout, stderr를 함께 남긴다.

  ```bash
  { echo '$ mytool convert in.csv -o out.json'; mytool convert in.csv -o out.json; echo "[exit $?]"; } \
    > qa-reports/<run>/logs/03-convert.txt 2>&1
  ```

- 사람이 자주 하는 실수: 인자 빠뜨리기, 없는 파일 경로, 공백·한글이 들어간 경로, 같은 출력 파일 덮어쓰기, Ctrl+C로 중단. 에러 메시지가 무엇이 잘못됐고 어떻게 고치면 되는지 알려 주는지 본다.
- 결과 파일이 있으면 열어서 내용까지 확인한다. 종료 코드 0은 파일이 맞다는 뜻이 아니다.

## 대화형 프롬프트

질문에 답하는 CLI는 입력을 순서대로 넣으며 출력을 기록한다. Unix는 `pexpect`, Windows는 `wexpect` 또는 stdin 파이프(`printf 'y\nmy-project\n' | mytool init`)를 쓴다. 각 질문이 나타났는지 확인한 뒤 답한다.

## TUI

tmux가 있으면 실제 터미널 화면을 텍스트로 찍을 수 있다.

```bash
tmux new-session -d -s qa -x 120 -y 40 'mytool ui'
tmux send-keys -t qa Down Down Enter
tmux capture-pane -t qa -p > qa-reports/<run>/logs/02-after-select.txt
tmux kill-session -t qa
```

tmux가 없는 Windows에서는 Python `pyte`로 가상 터미널을 만들거나, computer-use로 터미널 창을 찍는다.

## API 서버

- `app_process.py`로 띄우고, 실제 클라이언트가 보낼 요청을 `curl -i`로 보낸다. 요청과 응답 전체(상태 코드, 헤더, 본문)를 `logs/`에 남긴다.
- 같은 요청을 두 번 보내기, 잘못된 JSON, 인증 없이 호출, 큰 페이로드처럼 실제 클라이언트가 일으키는 상황을 넣는다.
- 요청마다 서버 로그에 무엇이 찍혔는지 함께 본다. 200이 나와도 로그에 예외가 있으면 "확인 필요"다.
