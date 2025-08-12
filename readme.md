## Setup

- **Install dependencies**:
```bash
pip install -r requirements.txt
```

- **Install Playwright Chromium driver**:
```bash
playwright install chromium
```

## Run

- **Start the app**:
```bash
uvicorn main:app --reload
```


## Overview

Automates QuillBot's AI Content Detector via Playwright and exposes it as a FastAPI service.

## Prerequisites

- **Python 3.9+**
- **Chromium driver via Playwright** (installed in Setup above)

## Configuration

- **Environment variables**:
  - `QB_HEADLESS` (default: `true`): set to `false` to see the browser UI.
  - `QB_DEBUG_SCREENSHOT` (default: `false`): set to `true` to save `quillbot_error.png` on errors.

### Example (Windows PowerShell)
```powershell
$env:QB_HEADLESS = "false"
uvicorn main:app --reload
```

## API

- **POST** `/detect`
  - **Request body**
    - **text**: string, required. Provide at least ~80 words (QuillBot requirement).
    - **language**: string, optional. One of `en`, `fr`, `es`, `de` (case-insensitive). Default `en`.
  - **Response**
    - `ok`: boolean
    - `result`: object with percentage strings:
      - `ai_generated`
      - `ai_generated_and_ai_refined`
      - `human_written_and_ai_refined`
      - `human_written`
  - **Errors**
    - `400` if input invalid (e.g., too few words)
    - `500` on unexpected errors (includes diagnostics)

### Example request
```bash
curl -X POST http://127.0.0.1:8000/detect \
  -H "Content-Type: application/json" \
  -d '{
    "text": "<your text with at least 80 words here>",
    "language": "en"
  }'
```

### Example response
```json
{
  "ok": true,
  "result": {
    "ai_generated": "35%",
    "ai_generated_and_ai_refined": "40%",
    "human_written_and_ai_refined": "60%",
    "human_written": "65%"
  }
}
```

## Notes

- The service drives the public QuillBot UI; availability and selectors may change.
- Default timeout for a detection run is ~75 seconds.
- Headless mode is enabled by default; set `QB_HEADLESS=false` to debug visually.


