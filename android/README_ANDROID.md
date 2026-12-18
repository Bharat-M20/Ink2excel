# Ink2Excel for Android

This guide explains how to run and use **Ink2Excel** on Android phones and tablets.

---

## Key Features on Android

- 📷 **Direct Photo Clicking (Camera)**: Tap the **"Take Photo (Camera)"** button to immediately open your phone's rear camera shutter and snap a photo of any handwritten table, ledger, or notebook.
- 📁 **Gallery Upload**: Tap **"Choose from Gallery"** to select an existing photograph or scan from your phone's photo library.
- ⚡ **Offline AI Pipeline**: Extracts document title, date, headers, rows, and cells using local handwriting intelligence.
- 📱 **Touch Review & Edit**: Tap any cell directly on your phone touchscreen to make edits or corrections.
- 📥 **Direct Android Downloads**: Tap **"Download Excel Spreadsheet (.xlsx)"** to automatically save the formatted Excel workbook straight into your Android device's standard **`Downloads`** folder (`/storage/emulated/0/Download`).
- 📲 **Home Screen App Icon (PWA)**: Install it as a standalone Android app directly from Chrome or Samsung Internet.

---

## 3 Ways to Run Ink2Excel on Android

### Method 1: Instant Mobile Mode via Wi-Fi & QR Code (Recommended)

No installation or technical setup is needed on your Android phone:

1. **Start Mobile Mode**:
   - In the Ink2Excel Windows app, click the **"📱 Android / Phone Mode"** button in the top bar.
   - *Or from terminal:* run `python run.py --mobile`.
2. **Connect from Android**:
   - Ensure your Android phone is connected to the same Wi-Fi network (or your phone's mobile hotspot).
   - Point your phone's camera at the QR code displayed on the screen, or open the URL shown (e.g., `http://192.168.0.100:8080`) in Google Chrome, Samsung Internet, or Firefox.
3. **Scan & Convert**:
   - Tap **"Take Photo (Camera)"** &rarr; point and snap a photo of the handwritten page.
   - Tap **"Convert to Excel"** &rarr; watch the progress bar.
   - Review the table and tap **"Download Excel Spreadsheet"**. The file is saved directly into your phone's **Downloads** folder.
4. **Install as Android App Icon**:
   - In Chrome, tap the 3 dots in the top-right corner &rarr; select **"Add to Home screen"** or **"Install app"**.
   - Ink2Excel will appear with its own icon on your Android home screen and open full-screen just like a native app.

---

### Method 2: Standalone Native Android APK (Android Studio)

For developers or organizations wanting to distribute a standalone APK:

1. Open **Android Studio**.
2. Select **Open an Existing Project** and choose the `android/` directory.
3. The project includes:
   - `AndroidManifest.xml` with `android.permission.CAMERA` and storage permissions.
   - `MainActivity.java` with a custom `WebChromeClient` providing native camera intent integration and `DownloadManager` for automatic Downloads directory placement.
4. Build APK: Select **Build &rarr; Build Bundle(s) / APK(s) &rarr; Build APK(s)**.
5. Transfer the generated `app-release.apk` to your phone and tap to install.

---

### Method 3: Direct On-Device Execution with Termux

To run Python and OCR entirely on your Android phone without needing a host computer:

1. Install **Termux** from F-Droid ([f-droid.org/packages/com.termux/](https://f-droid.org/packages/com.termux/)).
2. Copy the Ink2Excel project to your device.
3. Open Termux and run:
   ```bash
   bash android/setup_termux.sh
   ```
4. Open Chrome on your phone and browse to `http://127.0.0.1:8080`.
