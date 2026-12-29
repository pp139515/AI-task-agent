"""Browser automation tool - uses Playwright (headless Chromium) so it can
render JS-heavy pages, not just static HTML."""
from urllib.parse import urlencode

from playwright.sync_api import sync_playwright

MAX_CHARS = 4000


def browse_page(url: str) -> dict:
    """Navigate to a URL with a real browser and return the page title + visible text."""
    if not url.startswith(("http://", "https://")):
        url = "https://" + url

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(url, wait_until="networkidle", timeout=20000)
            title = page.title()
            text = page.inner_text("body")
            browser.close()

        text = " ".join(text.split())
        truncated = len(text) > MAX_CHARS
        return {
            "url": url,
            "title": title,
            "text": text[:MAX_CHARS],
            "truncated": truncated,
        }
    except Exception as e:
        return {"error": f"Failed to load {url}: {e}"}


def search_web(query: str, num_results: int = 5) -> dict:
    """Run a web search (via DuckDuckGo HTML, no API key needed) and return result links."""
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            page.goto(f"https://duckduckgo.com/html/?{urlencode({'q': query})}", wait_until="networkidle", timeout=20000)
            links = page.eval_on_selector_all(
                "a.result__a",
                "els => els.map(e => ({title: e.innerText, url: e.href}))",
            )
            found_nothing = page.locator(".no-results").count() > 0
            browser.close()
        if not links and not found_nothing:
            return {"error": "DuckDuckGo did not return search results. It may be blocking automated searches."}
        return {"query": query, "results": links[:num_results]}
    except Exception as e:
        return {"error": f"Search failed: {e}"}
