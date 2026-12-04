# 모바일 앱 테스트

## Android (adb)

```bash
emulator -list-avds
python <skill>/scripts/app_process.py start --name emu --log qa-reports/<run>/logs/emulator.log \
  --wait-log "Boot completed|boot completed" --timeout 300 -- emulator -avd <AVD이름> -no-snapshot-save
adb wait-for-device
adb shell getprop sys.boot_completed        # 1 이 나올 때까지

adb install -r app/build/outputs/apk/debug/app-debug.apk
adb shell am start -n <패키지>/<액티비티>
adb exec-out screencap -p > qa-reports/<run>/screenshots/01-launch.png
```

### 글자로 찾아서 탭하기

좌표를 짐작하지 말고 화면 구조에서 글자로 찾는다.

```bash
adb shell uiautomator dump /sdcard/ui.xml && adb pull /sdcard/ui.xml qa-reports/<run>/logs/ui.xml
```

`ui.xml`에서 `text="로그인"`(또는 `content-desc`)인 노드의 `bounds="[x1,y1][x2,y2]"`를 찾아 중심을 탭한다.

```bash
adb shell input tap <cx> <cy>
adb shell input text "qa@example.com"      # 공백은 %s, 한글은 직접 입력이 안 되므로 클립보드나 테스트용 영문 값 사용
adb shell input keyevent KEYCODE_BACK
```

### 관찰

- `adb logcat -c`로 비운 뒤 시나리오를 돌리고 `adb logcat -d > logs/logcat.txt`. `FATAL EXCEPTION`, `ANR`을 찾는다.
- 회전(`adb shell settings put system user_rotation 1`), 백그라운드 갔다 오기(홈 키 후 다시 실행), 네트워크 끊기(`adb shell svc wifi disable`)는 사람이 실제로 겪는 상황이다.

## iOS 시뮬레이터 (macOS)

```bash
xcrun simctl boot "iPhone 15"
xcrun simctl install booted <App>.app
xcrun simctl launch booted <bundle id>
xcrun simctl io booted screenshot qa-reports/<run>/screenshots/01-launch.png
```

simctl만으로는 탭할 수 없다. `idb`(`idb ui tap x y`, `idb ui describe-all`로 글자 찾기)가 있으면 쓰고, 없으면 computer-use로 시뮬레이터 창을 조작한다. 로그는 `xcrun simctl spawn booted log stream --predicate 'process == "<앱>"'`.

## 크로스플랫폼 프레임워크

- React Native/Expo, Flutter는 웹 타깃이 있으면 먼저 웹으로 띄워 `references/web.md` 방식으로 UI 흐름을 빠르게 확인하고, 네이티브 기능(카메라, 권한 팝업, 푸시)은 에뮬레이터에서 확인한다. 웹에서 확인한 것과 기기에서 확인한 것을 결과에 구분해 적는다.
