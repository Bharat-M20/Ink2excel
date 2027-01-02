# Ink2Excel for Android

## Try the app

Download [Ink2Excel.apk](../Ink2Excel.apk) (version 1.5.0) from this branch on an Android 7.0 or newer device. In the GitHub file view, use **Download raw file**. Open the APK in Downloads and follow Android’s installation prompts. Only install a build you trust. The APK uses a test signing key. Android may reject an update over a version signed with another key. Save any work before removing an older version.

1. Open **Ink2Excel** from the launcher. Choose a photo or use the camera.
2. Check the orientation. Use **Rotate** to put the writing upright. Tap **Crop**, drag the edges or corners around the writing, then tap **Use area**. **Reset** restores the original for selection. The source file stays intact.
3. Select **Table** for a ruled grid or aligned columns. Select **Notes** to put each detected line in a separate Excel row.
4. Tap **Read handwriting**. Compare the result with the photo. Tap any cell to see the original crop and edit the value. Yellow marks uncertain readings. Tap the **Check cells** count and use **Save & next** to step through them. **Edit grid** lets you add or remove rows and columns. Errors can also occur in unmarked cells.
5. For clearly separated whole numbers, tap **Try as whole number**. Inspect the suggestion, tap **Use** if correct, then **Confirm**. This option can omit decimal points or signs. Use the regular editor for amounts, dates and mixed codes.
6. Tap **Save Excel file**, choose a folder such as Downloads and save. Use **Open** with a spreadsheet viewer or **Share** to send a copy.

## Optional Cloud assist

**Read handwriting** uses the offline reader. **Cloud assist** needs a [private gateway](../cloud/README.md) and a configured provider. After connecting, choose OpenAI or Google Gemini. Check the destination, crop and selected mode before choosing **Send once**. Only the selected provider gets the image through your server. Uploading can incur charges.

A successful cloud scan opens the provider’s draft in the review grid. Numeric readings and disagreements are highlighted. With matching grid dimensions and table headings, tapping a disputed cell offers the offline reading. A missing or different offline layout marks the whole sheet for review. Use **Photo** to check positions. When a cloud scan fails, the app shows the local result if available.

## Text and printing

Tap **Text** on the review screen to see the current values as text. Edit a cell on the sheet to change the text. The copy, share and UTF-8 text file options use tabs between columns and line breaks between rows. Use **Print** to open the Android print dialog, where available. You can choose Save as PDF if your device offers it. Long lines wrap in print. Use Excel for exact column layout.

**Notes** reads English lines with the offline model. If the first reading is uncertain and contains no digits, it can try two different amounts of white space around the writing and compare the results against an English word list. Extra passes take longer and can still misread unusual names. Check the results against the original.

## Photographed forms

Use **Table** and keep the header, first and last item, and total in frame. The scanner follows slanted or slightly bent lines on a form, separates the writing from the surrounding print, and removes unused template rows. It retains empty columns between filled cells. The review grid gives more space to long descriptions.

When blue handwriting crosses a differently coloured line, the scanner tries to recover the parts of letters that extend through the line. For labelled description columns on colour and monochrome tables, it compares different readings of unclear handwriting using an offline English word list. If two readings of a word differ by one letter, a clear occurrence elsewhere in that column can influence the result. These choices stay highlighted. Similar looking words, names and abbreviations can be wrong.

For uncertain lowercase words in Notes and labelled descriptions, the scanner compares likely letter sequences with an English word list. It marks revised readings for review. Check spelling carefully, especially for names and product codes.

When it recognizes an **Amount** heading, the app can also check separated digits with a second offline model. A disagreement highlights the cell. Tap the cell and compare the suggested number against the photo before choosing **Use**. The suggestion never overwrites your sheet on its own. A missing suggestion does not guarantee that the amount is correct.

For a column labelled **Amount**, **Amt.** or **Net amount** with a final **Total** or **Grand Total** row, review compares the sum of decimal amounts, including ₹, Rs. and INR prefixes and Indian or Western thousands grouping, to the last value. It updates after an edit. The check assumes every entry belongs in the sum. Subtotals, other currencies, discounts, tax and split amount columns may need manual checking. The check never changes a scanned value. A matching total is only a cross-check.

## Scope and privacy

The app excludes its private files from Android backup and marks copied text as sensitive. The APK includes internet permission for optional Cloud assist. Offline scans need no PC, server, account or internet connection. Cloud assist sends the approved preview to your configured server and selected provider. Their privacy and retention terms apply. The app requires no camera permission or access to the entire photo library. Android handles capture, file selection and saving. Copying puts the text on the Android clipboard. Sharing, printing and saving to cloud storage can send data outside the device.

Photograph one page straight on in even light. Crop out unrelated material before scanning. The scanner allows 600 cells per sheet. It estimates small rotations and uses spacing and grid lines to separate cells. Strong perspective, unevenly spaced columns, cursive, merged cells, torn pages, complex forms and faint writing may require manual correction. Always verify totals, identifiers and dates. Save before leaving the review screen.

## Build and test

Use JDK 17 or 21, Android SDK platform 36 and build tools 35.0.0. Open the android folder in Android Studio or run the following from that directory. The Gradle wrapper downloads dependencies on the first build. Use gradlew.bat on Windows.

```sh
./gradlew :scanner-tests:test :app:testDebugUnitTest :app:assembleDebug
./gradlew :app:lintRelease :app:assembleRelease :app:bundleRelease
python3 verify_release.py app/build/outputs/apk/release/*.apk app/build/outputs/bundle/release/*.aab
```

The scanner tests execute the same Java segmentation, inference and spreadsheet code on a desktop JVM. Robolectric tests exercise Android 15 UI flows. The tests use the models under ink2excel/resources/ocr and the examples under benchmark/dataset from the parent repository. The scanner tests also generate a tilted JPEG with a merged header, shadow, unused cells and a printed footer. The test workbooks are under scanner-tests/build/test-sheets.

The older browser server and Termux scripts are separate tools. They are unnecessary for the Android APK.

## Measure recognition

Keep private photos and handwritten transcriptions outside the repository. Create a UTF-8 file called lines.tsv with no heading. Put one relative image path and its correct transcription on each line, separated by a tab. Use a separate, unseen set of writers for evaluation. Run from the android directory.

```sh
./gradlew :scanner-tests:benchmarkLines -Plines=/absolute/path/to/lines.tsv
```

The report shows aggregate edit distance divided by the number of reference letters and digits. It counts a rejected scan as an empty prediction. For quotations, also compare the exported cells against the source. Record missing rows, extra rows, exact descriptions, exact amounts including signs and decimals, and the number of incorrect amounts with no warning. Keep a separate set of real photos for that check.

## Prepare a Play release

1. Confirm the application ID and a new version code in app/build.gradle. Verify model and library notices, distribution rights, support contact and privacy disclosures before distribution.
2. Configure Play App Signing and keep the upload key in a secure location outside the repository. Use a local secret manager or protected CI environment to set all four variables below. Never share passwords or the keystore in an issue, a chat or a commit.
3. Run the tests, lint and bundle build above. Verify the signed bundle with `jarsigner -verify -verbose -certs app/build/outputs/bundle/release/app-release.aab` and compare its certificate to your upload certificate. The ELF script checks native load alignment only. Also run `zipalign -c -P 16 4 path/to/signed.apk` on the APK and test on a 16 KB device or emulator.
4. Use the Play internal testing track. Check an install and update, camera capture, orientation, file picker cancellation, offline scanning, long sheets, editing, saving, reopening in Excel, accessibility and memory use on low-end and recent Android phones. Inspect the Play pre-launch report. Resolve crashes and incorrect exports before release.
5. Publish an accurate privacy policy, link it in the app and Play listing, complete Data safety and other Play declarations and meet any testing requirements for the account. Verify the current target API requirement in Play Console.

| Environment variable | Value |
| --- | --- |
| INK2EXCEL_UPLOAD_STORE | Absolute path to the private upload keystore |
| INK2EXCEL_STORE_PASSWORD | Keystore password |
| INK2EXCEL_KEY_ALIAS | Upload key alias |
| INK2EXCEL_KEY_PASSWORD | Private key password |

With all four variables unset, the release artifacts are unsigned. Partial configuration fails the build. The test APK in this branch uses a separate development signature. A Play install may require removing that test build first. Save any open sheet before uninstalling.
