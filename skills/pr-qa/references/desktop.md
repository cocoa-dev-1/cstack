# 데스크톱 앱 테스트

## Electron

Playwright의 Electron 지원은 Node 쪽에만 있다(Python Playwright에는 없다). 프로젝트에 `playwright`가 없으면 프로젝트 밖 임시 폴더에 설치하고, 아래 스크립트도 그 폴더에 두고 실행한다(Node는 스크립트 위치 기준으로 `require`를 찾는다). 실행 후 스크립트 사본은 `qa-reports/<run>/scripts/`에 남긴다.

```bash
mkdir -p <임시폴더>/qa-electron && cd <임시폴더>/qa-electron && npm init -y >/dev/null && npm i playwright
node electron-qa.js <프로젝트>/qa-reports/<run>
```

```js
const { _electron: electron } = require('playwright');
const path = require('path');
const RUN = process.argv[2];
let n = 1;
const shot = async (win, label) => {
  const p = path.join(RUN, 'screenshots', `${String(n++).padStart(2, '0')}-${label}.png`);
  await win.screenshot({ path: p });
  console.log('[shot]', p);
};

(async () => {
  const app = await electron.launch({ args: ['<프로젝트>/main.js'], cwd: '<프로젝트>' });
  const win = await app.firstWindow();
  win.on('console', m => { if (m.type() === 'error') console.log('[console.error]', m.text()); });
  win.on('pageerror', e => console.log('[pageerror]', e.message));

  await win.waitForLoadState('domcontentloaded');
  await shot(win, 'launch');
  await win.getByRole('button', { name: '새 문서' }).click();
  await shot(win, 'after-new-document');

  await app.close();
})();
```

빌드된 실행 파일을 테스트할 때는 `electron.launch({ executablePath: '<경로>/MyApp.exe' })`를 쓴다. 메인 프로세스 로그(stdout)는 `app.process().stdout`에서 읽거나, `app_process.py`로 띄운 경우 로그 파일에서 본다.

## 네이티브 앱 (WPF, WinForms, Qt, Tauri 등)

### 접근성 트리로 조작 (우선)

사람이 버튼 이름을 보고 누르는 것과 가장 가까운 방법이다. Windows에서는 pywinauto(UIA 백엔드)를 쓴다.

```python
from pywinauto import Application
app = Application(backend="uia").start(r"C:\path\MyApp.exe")
win = app.window(title_re=".*MyApp.*")
win.wait("visible", timeout=30)
win.capture_as_image().save("qa-reports/<run>/screenshots/01-launch.png")
win.child_window(title="저장", control_type="Button").click_input()
win.capture_as_image().save("qa-reports/<run>/screenshots/02-after-save.png")
```

`win.print_control_identifiers()`로 화면에 있는 컨트롤 이름을 먼저 훑어보면 무엇을 누를 수 있는지 알 수 있다. 이름이 비어 있는 버튼이 많다면 접근성 문제로 결과에 적는다.

macOS는 AppleScript/`osascript`의 System Events, Linux는 `xdotool` + 스크린샷 도구(`import`, `gnome-screenshot`)를 쓴다.

Tauri는 웹뷰라서 `tauri-driver`(WebDriver)로 웹처럼 다룰 수 있다. 설정이 번거로우면 개발 모드의 프런트엔드를 브라우저에서 열어 웹 방식으로 UI를 확인하고, 네이티브 연동 부분만 아래 화면 조작으로 확인한다.

### 화면 좌표로 조작 (대안)

접근성 트리로 잡히지 않으면 computer-use 도구(사용 가능하면 `computer-use` 스킬을 먼저 불러 지침을 따른다)로 실제 화면을 보고 클릭한다. 클릭 전에 항상 스크린샷을 찍어 현재 위치를 확인하고, 클릭 후 다시 찍는다.

computer-use를 쓸 수 없을 때 Windows 전체 화면 스크린샷:

```powershell
Add-Type -AssemblyName System.Windows.Forms, System.Drawing
$b = [System.Windows.Forms.Screen]::PrimaryScreen.Bounds
$bmp = New-Object System.Drawing.Bitmap $b.Width, $b.Height
[System.Drawing.Graphics]::FromImage($bmp).CopyFromScreen($b.Location, [System.Drawing.Point]::Empty, $b.Size)
$bmp.Save("qa-reports\<run>\screenshots\01-screen.png")
```

## 관찰할 것

- 앱 로그 파일, stdout/stderr (`app_process.py`의 로그)
- 창 크기를 줄였을 때 레이아웃, 고DPI 배율에서 흐릿함
- 종료 후 프로세스가 남아 있는지 (`app_process.py status`)
