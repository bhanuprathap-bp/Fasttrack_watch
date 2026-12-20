# Fasttrack_watch

This repository contains files extracted from an Android APK, not the original
Gradle project or app source code. The workflow packages these compiled files
into a debug-signed APK; it does not rebuild the app from source.

On each push or pull request, GitHub Actions creates the
`fasttrack-watch-debug-apk` artifact. Download it from the workflow run to install
the APK. The workflow also runs manually with **Actions > Build test APK > Run
workflow**. GitHub Actions caches the test signing key so later workflow builds
can normally update an earlier test installation without uninstalling it.

To package and install locally, install Java 17 and Android SDK Build-Tools 35.0.0,
set `ANDROID_SDK_ROOT`, connect a device with USB debugging enabled, then run:

```powershell
python scripts/build_extracted_apk.py --install
```

The local debug keystore is saved under `build/` and reused for later builds. An
APK signed with this test key cannot update the original app signed by a different
key; uninstalling the original app first may erase its data. This APK is for local
testing only, not release or store distribution.
