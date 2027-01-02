# Ink2Excel Cloud assist

This optional gateway supports OpenAI vision and Google Gemini. The APK has no service URL or provider keys built in. The default **Read handwriting** button works without a server. The repository contains no active deployment.

## Set up a private server when ready

Use Python 3.12 in the `cloud` directory. For a hosted Python service, select this Git branch, set the root directory to `cloud`, install with `python -m pip install -r requirements.txt` and use the following start command behind an HTTPS endpoint.

```sh
gunicorn --bind "0.0.0.0:${PORT:-8000}" --workers 1 --threads 4 --timeout 90 app:app
```

Require a valid TLS certificate and disable public HTTP access. Configure the proxy to limit request size to 4 MiB, set request timeouts, redact Authorization and suppress body logging. Use `GET /healthz` for liveness. It gives no indication of provider availability. No database is required.

Enter secrets only in the host's protected environment settings. Keep them out of the repository, APK, support tickets and chat. Generate a private access token locally with `python -c "import secrets; print(secrets.token_hex(32))"` and store it in a password manager.

| Server variable | Purpose |
| --- | --- |
| INK2EXCEL_TOKEN | Required random 64-character lowercase hex access token for this private installation |
| OPENAI_API_KEY | Enables OpenAI when set |
| GEMINI_API_KEY | Enables Google Gemini when set |
| OPENAI_MODEL | Defaults to gpt-4.1-mini. Must support images and strict structured outputs through Chat Completions |
| GEMINI_MODEL | Defaults to gemini-2.5-flash. Must support image input and responseJsonSchema through generateContent |
| SCANS_PER_HOUR | Defaults to 30 provider requests per process, including failed calls |

Set either or both API keys. The provider list reflects configured keys only. Check current model availability, pricing and data handling for the account and region before using real documents. See the [OpenAI vision guide](https://platform.openai.com/docs/guides/images-vision) and [Gemini image guide](https://ai.google.dev/gemini-api/docs/image-understanding). A consumer chat subscription does not provision an API key.

## Connect Android

1. Choose a photo, crop to the necessary area and choose Table or Notes. Use a generated example from benchmark/dataset for the first test.
2. Tap **Cloud assist**. Enter the server origin, such as `https://ocr.example.org`, and the private **INK2EXCEL_TOKEN**. Never enter an OpenAI or Google API key in Android.
3. **Connect** checks which providers are enabled. Choose one, verify the server and recipient, then tap **Send once** if you consent. **Cancel** leaves the image on the phone. Canceling after upload cannot recall it.
4. Inspect the result. Every numeric reading, provider warning and disagreement needs review. Tap a cell with a different local result to see the offline option. If layouts differ, check all rows and blank positions against the photo. Save to Excel only after verifying amounts, dates and totals.
5. To clear the in-memory connection, tap **Cloud assist** on a preview and choose **Disconnect**. Replacing the server token and restarting the service revokes old tokens.

## Data flow and limits

- Authenticated `GET /v1/providers` sends the gateway token with no image. Authenticated `POST /v1/scan/{openai|gemini}/{table|notes}` accepts a JPEG of the current preview. The phone re-encodes visible pixels without original file metadata. The gateway decodes and re-encodes the image and sends it to the selected provider. It sends no existing workbook, editor contents or local OCR result.
- The gateway processes images and responses in memory. It has no application-level document storage. Hosting and provider policies may allow logging, retention or training, particularly on free API tiers. OpenAI requests set store to false. That setting alone does not guarantee zero retention. Check provider terms and configure the host before processing private documents.
- Responses contain a rectangular array of strings named `rows` and an array of uncertain spreadsheet references named `uncertain`. Limits include 2,000 pixels on the longest edge, 600 cells and 500 characters per cell. The gateway rejects incomplete or malformed responses. The app can use its local scan if the cloud request fails. It never automatically switches providers.
- The service permits two simultaneous scans and keeps a rolling in-memory request counter. Restarts reset it. Set separate provider spending controls and alerts. The shared token is for private testing. Before public distribution implement individual user authentication, revocation, persistent per-user quotas and abuse monitoring. Complete the privacy policy, in-app disclosures and Google Play Data safety declarations for the actual deployment.

## Verify the integration

From the repository root in a separate virtual environment run the following.

```sh
python -m pip install -r cloud/requirements.txt
python -m unittest discover -s cloud -v
```

These tests generate images and simulate provider responses without API charges. Android tests cover consent, cancellation, failed scans, grid comparison, manual corrections and workbook export. Before release, compare both real providers with the local scanner on the same unseen, consented documents. Track exact amounts, omitted rows, extra rows, description accuracy, unflagged errors, latency and cost per page. A matching total alone cannot verify a quotation.
