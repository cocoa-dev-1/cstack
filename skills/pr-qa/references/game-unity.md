# 게임 테스트 (Unity 중심)

게임에서 "사람처럼 테스트"는 실제로 플레이해 보는 것이다. 씬이 열리는지가 아니라, 입력을 넣었을 때 캐릭터가 움직이고, 점수·체력 같은 HUD가 바뀌고, 메뉴를 오갈 수 있는지를 본다.

## 방법 고르기

1. **에디터 Play 모드** (권장): 실행 중인 Unity 에디터를 `unity-cli` 또는 `unity-pipeline` 스킬로 제어한다. 사용할 수 있으면 해당 스킬을 먼저 불러 지침을 따른다. Play 모드 진입, C# 스니펫 실행, 콘솔 로그 읽기가 된다.
2. **빌드 실행**: 실제 플레이어 빌드를 띄우고 OS 수준 입력(computer-use 등)으로 조작한다. 최종 사용자 환경과 가장 같지만 느리다.
3. **WebGL 빌드**: 브라우저에서 띄우고 `references/web.md`의 캔버스 방식으로 조작한다.

## 에디터 Play 모드에서

- 스크린샷: Play 모드에서 `ScreenCapture.CaptureScreenshot("<절대경로>/01-start.png")`를 실행한다. 다음 프레임 끝에 저장되므로, 저장 파일이 생길 때까지 기다린 뒤 Read로 연다.
- 입력: 새 Input System을 쓰면 `InputSystem.QueueStateEvent` / `InputState.Change`로 키·패드 입력을 넣을 수 있다. 레거시 Input Manager는 코드로 입력을 주입하기 어렵다. 그럴 때는 게임 창에 포커스를 두고 OS 입력(computer-use)으로 누르거나, 입력을 받는 컴포넌트의 공개 메서드를 직접 호출한다. 후자는 입력 처리 자체는 검증하지 못하므로 결과에 그렇게 적는다.
- 상태 확인: 화면과 함께 C# 스니펫으로 실제 값을 읽는다(`FindObjectOfType<Player>().transform.position`, HUD 텍스트 등). "화면에서 점수가 10으로 보임 + 내부 값도 10"이 가장 강한 증거다.
- 관찰: 에디터 콘솔의 Error/Exception, 프레임이 눈에 띄게 끊기는지.

## 빌드를 실행해서

```bash
python <skill>/scripts/app_process.py start --name game --log qa-reports/<run>/logs/player.log \
  --wait-log "Initialize engine|Loading scene" --timeout 120 -- \
  "Build/MyGame.exe" -screen-fullscreen 0 -screen-width 1280 -screen-height 720 -logFile -
```

- `-logFile -`는 Player 로그를 stdout으로 보내 로그 파일에 쌓이게 한다. 예외(`Exception`, `NullReferenceException`)를 검색한다.
- 창 모드·고정 해상도로 띄워야 스크린샷 좌표가 안정적이다.
- 조작은 computer-use로: 스크린샷 → 클릭/키 입력 → 잠깐의 연출을 기다림 → 스크린샷.

## 게임에서 볼 것

- 시작 → 메인 메뉴 → 게임 시작 → 일시정지 → 메뉴 복귀 → 다시 시작 흐름
- 입력에 대한 즉각적인 반응(이동, 점프, 공격), HUD 값 변화
- 씬 전환 후 남은 오브젝트, 사운드 겹침(로그로 확인 가능한 범위에서)
- 해상도·화면비를 바꿨을 때 UI 앵커
- 실패·사망·게임오버 같은 예외 흐름
