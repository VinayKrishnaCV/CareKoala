<h1 align="center">CareKoala</h1>

<p align="center">
  <strong>CareKoala checks text on a Windows PC and alerts a trusted person on Android.</strong>
</p>

<p align="center">
  <a href="https://github.com/VinayKrishnaCV/CareKoala/releases/download/v0.4.6/CareKoala-Setup-0.4.6-x64.exe"><strong>Windows installer</strong></a> &nbsp; · &nbsp;
  <a href="https://github.com/VinayKrishnaCV/CareKoala/releases/download/v0.4.6/CareKoala-Guardian-0.4.6.apk"><strong>Android APK</strong></a> &nbsp; · &nbsp;
  <a href="https://github.com/VinayKrishnaCV/CareKoala/releases/tag/v0.4.6">v0.4.6 release notes</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/pc-overview-dark.png">
    <img src="docs/screenshots/pc-overview.png" width="74%" alt="Windows Overview with monitoring enabled, a pause button and the three score ranges">
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/guardian-people-dark.png">
    <img src="docs/screenshots/guardian-people.png" width="23%" alt="Guardian on Android showing three example people, one pending unlock and one paused profile">
  </picture>
</p>

<p align="center"><sub><a href="docs/screenshots/pc-overview.png">Windows Overview</a> &nbsp; · &nbsp; <a href="docs/screenshots/guardian-people.png">Guardian for Android</a> &nbsp; · &nbsp; Fictional profiles</sub></p>

If someone is being harassed in a group chat, they may want help without sharing the conversation. CareKoala can send their guardian an encrypted check-in request. The guardian can then call or message them directly. **Screenshots and recognized text stay on the PC.**

[Try a screenshot](#try-a-screenshot) · [Pair a phone](#pair-a-phone) · [Understand real mode](#real-mode) · [Privacy](#privacy-and-security) · [Build from source](#source-and-setup)

## Try a screenshot

You can try a manual check with just the Windows app. No phone or account is required.

1. Install CareKoala on **Windows 10 or 11 x64**. The installer includes the text reader and the trained model. It is unsigned, so Windows may show an unknown publisher warning. [Check the download](CODE_SIGNING.md) against the [SHA-256 checksums](https://github.com/VinayKrishnaCV/CareKoala/releases/download/v0.4.6/SHA256SUMS.txt).
2. Open **Check screen text** and choose **Capture selected screen** or **Choose screenshot**.
3. Review the recognized text, correct any errors and select **Analyze reviewed text**. A manual check contacts a paired guardian only if you choose to send an alert.

For repeated checks while the review window is open, choose the pause between cycles and select **Start periodic capture**. Use **Stop** to end the checks.

## Pair a phone

Install the signed Guardian APK on **Android 8 or newer**. Set a screen lock on the phone so the guardian can verify their identity for unlocks. Both devices need internet access for pairing and alerts.

1. **On the PC**, open **Guardian**. Enter a name the guardian will recognize and select **Create pairing QR & code**.
2. **On the phone**, choose **Add person**, enter your name and tap **Scan PC QR code**. If you’re apart, enter the private `CK2-` code and tap **Connect using code**.
3. **On the PC**, check the guardian’s name and select **Approve guardian** within ten minutes.
4. **On the phone**, allow notifications. Open **People** and check that the PC is listed and receiving alerts.
5. **On the PC**, select **Guardian → Send test notification**. Confirm the warning arrives on the phone. **Test on this phone only** checks Android notifications without testing the PC connection.

<details>
<summary>See the pairing screens</summary>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/pc-setup-dark.png">
    <img src="docs/screenshots/pc-setup.png" width="78%" alt="Guardian tab in the Windows app, with the PC name and Create pairing QR and code button">
  </picture>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/screenshots/guardian-add-dark.png">
    <img src="docs/screenshots/guardian-add.png" width="18%" alt="Android Add person form with the guardian name, QR scanner and manual code field">
  </picture>
</p>

The same invitation sets up alerts and guardian unlock. Share the code privately. Neither person needs to enter a server address, topic or public key.

</details>

**Camera unavailable?** If Android shows a scanner error after you deny camera access, tap **OK**. Enter the code shown below the PC’s QR image and select **Connect using code**. You can continue without restarting the phone.

Guardian supports up to ten people. Each has separate keys, alert history and receiving preferences. Pairings survive restarts. To replay setup, select **Setup guide** on Windows or **Settings → Setup guide** on Android.

## Real mode

**Agree on monitoring with everyone who uses the PC.** Real mode reads every display, including other apps and notifications. Keep the paired phone available. **There is no offline recovery code if the guardian is unavailable.**

Once the test warning arrives, open **Overview → Start real mode**. Each cycle waits for the previous one to finish. CareKoala skips repeated work on unchanged screens and avoids repeating the same alert while a concern continues.

| Score | What happens on the PC | What the guardian receives |
| --- | --- | --- |
| 0–5 | Monitoring continues. | No score-based alert. |
| 6–7 | Monitoring continues. | An encrypted request to check in. |
| 8–10 | Monitoring pauses. An unlock screen covers every display. | A check-in request with an encrypted one-time unlock key. |

Personal trigger words can also request a check-in. A later score of 8 or higher still triggers the unlock screen.

**To unlock**, open **People → Review check-in** on the phone. Contact the person first. Select the person’s unlock button and authenticate, or choose **Read key instead** and give them the key to type on the PC. Wait for **PC unlocked**. The PC sends that confirmation after accepting the key. Monitoring stays paused until the PC user restarts it.

**Test guardian unlock** deliberately pauses the PC. Only run it with the guardian ready. The overlay runs at the application level and leaves Windows security controls available.

### What the score can miss

OCR mistakes, sarcasm and quoted messages can change a score. In [1,017 labeled examples](NewModel/CareKoala/training/reports/V5-COMPARISON.md), V5 Protect missed 34 of 251 expected lockdowns and triggered 25 false lockdowns among the other 766 cases. A low score cannot establish that someone is safe. CareKoala is not an emergency service.

## PC controls

- **Overview** starts or pauses monitoring. Closing the window leaves CareKoala in the system tray. Open it from the tray to see the latest check.
- **Protection** manages personal trigger words and optional startup at Windows sign-in. A saved monitoring session can resume in the tray.
- **Domain protection** uses the [StevenBlack blocklist](https://github.com/StevenBlack/hosts) and the Windows hosts file. It requires administrator approval, preserves custom entries and updates daily. Blocking continues after the app closes. It cannot cover direct IP connections or every new scam. [Manage or remove the blocklist](<boundary-ml 5/electron-app/DOMAIN-PROTECTION.md>).
- **Guardian** manages pairing and connection tests. Both apps remember your light or dark theme.

## Privacy and security

The PC reads text with optical character recognition (OCR) and then scores it locally. Screen images, recognized text, trigger words and scores stay on the PC. The apps use [ntfy.sh](https://ntfy.sh/) to relay AES-256-GCM encrypted messages. The relay can observe routing, timing and network metadata. Network outages and Android battery restrictions can delay delivery.

The Android app generates the guardian’s RSA private key in Android Keystore. It stays on the phone. The PC encrypts each timestamped one-time key with the guardian’s public key. Unlock replies use a separate authenticated channel. Each completion receipt identifies the original request, so it cannot dismiss a newer request or another person’s alert.

## Source and setup

| Component | Implementation |
| --- | --- |
| [Windows app](<boundary-ml 5/electron-app/README.md>) | [Electron](https://github.com/electron/electron), screen capture, system tray, QR pairing and unlock overlay |
| [Local workers](<boundary-ml 5/README.md>) | FastAPI, Uvicorn, [EasyOCR](https://github.com/JaidedAI/EasyOCR), PyTorch, OpenCV and Pillow |
| [Guardian](guardian-android/README.md) | Android, Material Components, [ZXing](https://github.com/journeyapps/zxing-android-embedded), Android Keystore and background delivery |
| [Model and training](NewModel/CareKoala/README.md) | [llama.cpp](https://github.com/ggml-org/llama.cpp) b11036, Llama 3.2 1B Instruct Q4_K_M and the V5 Protect LoRA adapter |
| [Website](website/README.md) | Static download page and release metadata |

The source downloader retrieves the base model, OCR weights and runtime. Supply the trained V5 Protect adapter separately for real inference. The Windows installer includes it. The [Lite OCR preview and benchmarks](<boundary-ml 5/PERFORMANCE.md>) are available for source builds.

<details>
<summary>Testing and release verification</summary>

Version 0.4.6 passed 66 desktop tests, 49 backend tests, 22 Android tests and 12 release checks. Android lint reported two orientation warnings for the QR scanner and no errors.

The signed APK was tested on an Android 15 emulator for onboarding, notification permission, a local notification, theme persistence and reopening. Separate test profiles exercised encrypted pairing, replay handling and restart recovery over a local relay. This does not measure public relay availability or background delivery on a physical phone. The screenshots show the desktop renderer and an offline Android preview with sample data.

[Build and release checks](ci/README.md) · [Signing policy](CODE_SIGNING.md) · [Changelog](CHANGELOG.md)

</details>

[Apache 2.0 license](LICENSE) · Built with Llama. Third-party components retain their own license terms.
