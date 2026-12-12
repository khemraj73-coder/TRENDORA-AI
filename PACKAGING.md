# Packaging — Windows, Android, iOS installable apps

TRENDORA AI ships as three installable artifacts plus the Docker deployment
(`docker-compose.yml`). Build outputs are git-ignored; run the commands
below on a suitable host to regenerate them.

## Windows desktop app (`TRENDORA-AI-Setup.exe`) — native window

Structure: **Electron shell** (`packaging/electron`) that spawns the bundled
PyInstaller backend sidecar and loads the UI in its own app window (no
browser). electron-builder's NSIS installer is per-user with Start
Menu/Desktop shortcuts. First run creates `%LOCALAPPDATA%\TRENDORA-AI`
(fallback: `~\TRENDORA-AI`) with its own SQLite database, media folder, and
generated secrets; migrations run automatically.

```powershell
cd frontend; npm install; npm run build; cd ..
.\.venv\Scripts\python.exe -m pip install pyinstaller
.\.venv\Scripts\pyinstaller.exe packaging\trendora.spec --noconfirm
Move-Item dist\TRENDORA-AI packaging\dist\TRENDORA-AI
cd packaging\electron; npm install
npx electron-builder --win nsis
# Output: packaging\output-electron\TRENDORA AI Setup 0.1.0.exe
```

> Build note: run electron-builder from a path **without spaces**
> (e.g. copy `packaging/` to `C:\tb\packaging`) — the bundled
> `app-builder.exe` cannot execute from paths containing spaces on this
> host. The legacy Inno Setup project (`packaging/trendora.iss`) builds a
> backend-only installer that opens the default browser instead; the
> Electron NSIS installer is the supported desktop build.

Optional engines (Piper/Kokoro/Chatterbox/Whisper) are **not** bundled in the
desktop installer (size); install them separately and point the env vars in
`SETUP.md` at them. The core app (trends, scripts, rendering via FFmpeg if
installed, publishing with your OAuth accounts) works without them.

## Android app (APK)

Structure: Capacitor wrapping the built frontend (`frontend/dist`), talking
to a TRENDORA AI backend server. In the app, open **Security Center →
App server URL** and set your backend address (cloud URL or LAN IP, e.g.
`http://192.168.1.10:8000`) — it is stored on-device.

```powershell
cd frontend
npm install
npm i @capacitor/core @capacitor/cli @capacitor/android
npm run build
npx cap add android
npx cap sync
# Build debug APK (installable, debug-signed):
cd android
$env:JAVA_HOME="C:\Program Files\Microsoft\jdk-17.0.21.103-hotspot"
.\gradlew.bat assembleDebug
# APK: android\app\build\outputs\apk\debug\app-debug.apk
```

Requirements: JDK 17 + Android SDK (`platforms;android-34`,
`build-tools;34.0.0`, `platform-tools`). For Play Store distribution, build
a signed release AAB with your own keystore (`gradlew bundleRelease`).

## iOS app (IPA) — requires macOS

Capacitor's iOS platform can only be generated and built on macOS with
Xcode 15+ and an Apple Developer account (free provisioning allows personal
devices; App Store distribution needs the paid program).

```bash
cd frontend
npm install
npm i @capacitor/core @capacitor/cli @capacitor/ios
npm run build
npx cap add ios
npx cap sync
# Open ios/App/App.xcworkspace in Xcode, set your signing team, Archive -> IPA
```

The same **App server URL** setting (Security Center page) configures the
backend address inside the iOS app.

## What is verified

- Windows: PyInstaller onedir build + Inno Setup installer compile are run
  on the development host (see TEST_REPORT.md for the current status).
- Android: debug APK assembly is run on the development host when the SDK
  is present.
- iOS: cannot be built on Windows; `capacitor.config.json` is committed so
  the Mac build is a two-command operation.
