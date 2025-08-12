from __future__ import annotations

import time
import os
import logging
from typing import Dict, Optional
import sys
import asyncio

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright
import traceback


class DetectRequest(BaseModel):
    text: str = Field(..., description="Text to analyze in QuillBot AI Detector")
    language: Optional[str] = Field(
        default="en",
        description="Language code or label (default: English)",
    )


# Ensure Playwright can spawn subprocesses on Windows (required for driver)
if sys.platform.startswith("win"):
    try:
        asyncio.set_event_loop_policy(asyncio.WindowsProactorEventLoopPolicy())
    except Exception:
        pass


# Basic logging setup
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("quillbot-detector")

def detect_with_quillbot(
    text: str,
    language: str = "en",
    timeout_seconds: int = 75,
) -> Dict[str, str]:
    if not text or not text.strip():
        raise ValueError("Text is empty")

    # QuillBot UI often requires ~80+ words for analysis. Enforce to avoid "--%".
    min_words = 80
    if len(text.split()) < min_words:
        raise ValueError(f"Text too short for analysis. Provide at least {min_words} words.")

    with sync_playwright() as p:
        headless_env = os.getenv("QB_HEADLESS", "true").lower() in {"1", "true", "yes"}
        browser = p.chromium.launch(headless=headless_env)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/126.0.0.0 Safari/537.36"
            ),
            locale="en-US",
        )
        page = context.new_page()
        try:
            page.goto(
                "https://quillbot.com/ai-content-detector",
                wait_until="networkidle",
                timeout=60000,
            )

            # Ensure editor is ready
            editor = page.locator('[data-testid="aidr-input-editor"]')
            editor.wait_for(state="visible", timeout=15000)

            # Clear and TYPE to trigger input events properly in React contenteditable
            editor.click()
            editor.press("Control+A")
            editor.press("Delete")
            editor.type(text, delay=5)
            page.wait_for_timeout(300)

            # Optionally select language if needed; default is English on load.
            # If a different language is requested and a tab exists, click it by test id.
            lang_to_testid = {
                "en": "aidr-multiLanguage-tabs >> [data-testid=multi-lingual-en-tab]",
                "english": "aidr-multiLanguage-tabs >> [data-testid=multi-lingual-en-tab]",
                "fr": "aidr-multiLanguage-tabs >> [data-testid=multi-lingual-fr-tab]",
                "french": "aidr-multiLanguage-tabs >> [data-testid=multi-lingual-fr-tab]",
                "es": "aidr-multiLanguage-tabs >> [data-testid=multi-lingual-es-tab]",
                "spanish": "aidr-multiLanguage-tabs >> [data-testid=multi-lingual-es-tab]",
                "de": "aidr-multiLanguage-tabs >> [data-testid=multi-lingual-de-tab]",
                "german": "aidr-multiLanguage-tabs >> [data-testid=multi-lingual-de-tab]",
            }
            sel = lang_to_testid.get(language.lower(), None)
            if sel:
                try:
                    page.locator(sel).first.click(timeout=3000)
                except Exception:
                    # Non-fatal if language tab not clickable
                    pass

            # Click Detect AI
            detect_btn = page.locator('[data-testid="aidr-primary-cta"]').first
            detect_btn.wait_for(state="visible", timeout=15000)
            detect_btn.scroll_into_view_if_needed()
            detect_btn.click()
            page.wait_for_timeout(300)
            # Fallback trigger via keyboard shortcut advertised by UI
            try:
                page.keyboard.press("Control+Enter")
            except Exception:
                pass

            # Wait for any of the score outputs to resolve from "--%" to a number
            ai_pct = page.locator('[data-testid="aidr-output-ai-score-percentage"]').first
            ai_refined_pct = page.locator('[data-testid="aidr-output-ai-paraphrased-score-percentage"]').first
            human_refined_pct = page.locator('[data-testid="aidr-output-human-paraphrased-score-percentage"]').first
            human_pct = page.locator('[data-testid="aidr-output-human-score-percentage"]').first

            # Ensure the result nodes are attached
            for loc in (ai_pct, ai_refined_pct, human_refined_pct, human_pct):
                try:
                    loc.wait_for(state="attached", timeout=15000)
                except PlaywrightTimeoutError:
                    # The page sometimes renders lazily; continue to polling
                    pass

            deadline = time.time() + timeout_seconds
            last_values = {"ai": "--%", "ai_refined": "--%", "human_refined": "--%", "human": "--%"}

            def read_values() -> Dict[str, str]:
                return {
                    "ai": ai_pct.inner_text(timeout=1000) if ai_pct.count() else "--%",
                    "ai_refined": ai_refined_pct.inner_text(timeout=1000) if ai_refined_pct.count() else "--%",
                    "human_refined": human_refined_pct.inner_text(timeout=1000) if human_refined_pct.count() else "--%",
                    "human": human_pct.inner_text(timeout=1000) if human_pct.count() else "--%",
                }

            # Ensure output region is in view (sometimes lazy-rendered)
            try:
                page.locator('[data-testid="aidr-output-box"]').first.scroll_into_view_if_needed()
            except Exception:
                pass

            # Poll until any value appears or timeout
            while time.time() < deadline:
                try:
                    last_values = read_values()
                except Exception:
                    # transient read error; keep polling
                    last_values = last_values
                if any(v.strip() != "--%" and v.strip() for v in last_values.values()):
                    break
                page.wait_for_timeout(500)

            return {
                "ai_generated": last_values.get("ai", "--%"),
                "ai_generated_and_ai_refined": last_values.get("ai_refined", "--%"),
                "human_written_and_ai_refined": last_values.get("human_refined", "--%"),
                "human_written": last_values.get("human", "--%"),
            }
        except Exception:
            # Optional debug screenshot on failure
            if os.getenv("QB_DEBUG_SCREENSHOT", "").lower() in {"1", "true", "yes"}:
                try:
                    page.screenshot(path="quillbot_error.png", full_page=True)
                except Exception:
                    pass
            raise
        finally:
            context.close()
            browser.close()


app = FastAPI(title="QuillBot AI Detector Automation")


@app.post("/detect")
def detect_endpoint(req: DetectRequest):
    try:
        logger.info(
            "API /detect called: language=%s, text_len=%d", (req.language or "en"), len(req.text or "")
        )
        result = detect_with_quillbot(text=req.text, language=req.language or "en")
        logger.info("API /detect result: %s", result)
        return {"ok": True, "result": result}
    except ValueError as exc:
        # Input-related issue (e.g., too few words)
        msg = str(exc) or exc.__class__.__name__
        logger.warning("API /detect 400: %s", msg)
        raise HTTPException(status_code=400, detail=msg)
    except Exception as exc:
        # Surface richer diagnostics
        msg = str(exc) or repr(exc)
        tb = traceback.format_exc()
        logger.error("API /detect 500: %s\n%s", msg, tb)
        raise HTTPException(
            status_code=500,
            detail={"type": exc.__class__.__name__, "message": msg, "trace": tb},
        )


if __name__ == "__main__":
    # Simple manual test runner
    sample = (
        "This is a longer sample passage intended to satisfy the minimum length required "
        "by the QuillBot AI Detector for analysis. It contains many sentences that together "
        "exceed eighty words so the detector can run properly. The content discusses a range "
        "of ordinary topics, including writing style, clarity, and structure. It mixes short "
        "and long sentences to add variation and avoid repetitive phrasing. While this text "
        "does not aim to deliver deep insights, it provides enough material to exercise the "
        "automation workflow reliably. After detection, the program should report percentages "
        "for AI-generated, AI-refined, human-refined, and human-written categories."
    )
    print(detect_with_quillbot(sample))


