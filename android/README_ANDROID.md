# Ink2Excel for Android

## Try the app

Download [Ink2Excel.apk](../Ink2Excel.apk) (version 1.2.0) from this branch on an Android 7.0 or newer device. In the GitHub file view, use **Download raw file**. Open the APK in Downloads and follow Android’s installation prompts. Only install a build you trust. The APK uses a test signing key. Android may reject an update over a version signed with another key. Save any work before removing an older version.

1. Open **Ink2Excel** from the launcher. Choose a photo or use the camera.
2. Check the orientation. Use **Rotate** to put the writing upright.
3. Select **Table** for a ruled grid or aligned columns. Select **Notes** to put each detected line in a separate Excel row.
4. Tap **Read handwriting**. Compare the result with the photo. Tap any cell to see the original crop and edit the value. Yellow marks uncertain readings. Errors can also occur in unmarked cells.
5. For clearly separated whole numbers, tap **Try as whole number**. Inspect the suggestion, tap **Use** if correct, then **Confirm**. This option can omit decimal points or signs. Use the regular editor for amounts, dates and mixed codes.
6. Tap **Save Excel file**, choose a folder such as Downloads and save. Use **Open** with a spreadsheet viewer or **Share** to send a copy.

## Photographed forms

Use **Table** and keep the header, first and last item, and total in frame. The scanner follows slanted or slightly bent lines on a form, separates the writing from the surrounding print, and removes unused template rows. It retains empty columns between filled cells. The review grid gives more space to long descriptions.

When blue handwriting crosses a differently coloured line, the scanner tries to recover the parts of letters that extend through the line. In a labelled description column it compares different readings of unclear handwriting using an offline English word list. If two readings of a word differ by one letter, a clear occurrence elsewhere in that column can influence the result. These choices stay highlighted. Similar looking words, names and abbreviations can be wrong.

For a column labelled **Amount** with a final **Total** or **Grand Total** row, review compares the sum of simple decimal amounts to the last value. It updates after an edit. The check assumes every entry belongs in the sum. Subtotals, currencies, discounts, tax and split amount columns may need manual checking. The check never changes a scanned value. A matching total is only a cross-check.

## Scope and privacy

The app runs locally with bundled models. It requires no PC, network permission, server address, account, camera permission or access to the entire photo library. Android handles capture, file selection and saving. Selecting a cloud storage destination or sharing a workbook can send that file outside the device.

Photograph one page straight on in even light. Crop out unrelated material before import. The scanner allows 600 cells per sheet. It estimates small rotations and uses spacing and grid lines to separate cells. Strong perspective, unevenly spaced columns, cursive, merged cells, torn pages, complex forms and faint writing may require manual correction. Always verify totals, identifiers and dates. Save before leaving the review screen.

## Build and test

Use JDK 17 or 21, Android SDK platform 36 and build tools 35.0.0. Open the android folder in Android Studio or run the following from that directory. The Gradle wrapper downloads dependencies on the first build. Use gradlew.bat on Windows.

```sh
./gradlew :scanner-tests:test :app:testDebugUnitTest :app:assembleDebug
./gradlew :app:assembleRelease :app:bundleRelease
```

The scanner tests execute the same Java segmentation, inference and spreadsheet code on a desktop JVM. Robolectric tests exercise Android 15 UI flows. The tests use the models under ink2excel/resources/ocr and the examples under benchmark/dataset from the parent repository. The scanner tests also generate a tilted JPEG with a merged header, shadow, unused cells and a printed footer. The test workbooks are under scanner-tests/build/test-sheets.

A Play release needs the developer’s signing setup, physical-device checks, listing and policy declarations, and Play Console submission. Keep the upload key private. The unsigned release bundle is built under app/build/outputs/bundle/release.

The older browser server and Termux scripts are separate tools. They are unnecessary for the Android APK.
