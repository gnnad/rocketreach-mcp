"""CLI: serve | save-session | crawl (one-shot, for testing without an MCP client)."""
import argparse
import asyncio
import json
import logging
import os
import sys

from .config import SESSION_FILE, ensure_dirs


async def _save_session(output: str) -> None:
    from playwright.async_api import async_playwright
    print(f"[INFO] A browser will open. Log in to RocketReach, then press ENTER here.\n"
          f"[INFO] Session will be saved to: {output}")
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=False, args=["--no-sandbox"])
        ctx = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
            viewport={"width": 1920, "height": 1080})
        page = await ctx.new_page()
        await page.goto("https://rocketreach.co/login")
        await asyncio.to_thread(input)
        if "/dashboard" not in page.url and "/person" not in page.url:
            print(f"[WARNING] Current URL is {page.url} - you may not be logged in. ENTER to save anyway, Ctrl+C to cancel.")
            await asyncio.to_thread(input)
        await ctx.storage_state(path=output)
        await browser.close()
    print(f"[OK] Saved {output}. Mount/copy it to the server's RR_SESSION_FILE, or send it with the upload_session tool.")


async def _crawl(a) -> None:
    from .runner import run_crawl
    r = await run_crawl(a.url, a.start, a.num_pages, a.page_size, a.continuous, a.max_batches,
                        not a.headed, a.timeout, a.max_retries, a.retry_delay, a.exponential_backoff,
                        a.max_seconds, limit=a.limit)
    out = a.output
    with open(out, "w", encoding="utf-8") as f:
        json.dump(r, f, indent=2, ensure_ascii=False, default=str)
    print(f"{r['status']}: {r['count']} contacts -> {out}" + (f" (error: {r['error']})" if r["error"] else ""))


def main() -> None:
    ap = argparse.ArgumentParser(prog="rocketreach-mcp")
    sub = ap.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("serve", help="run the MCP server")
    s.add_argument("--transport", choices=["stdio", "http"], default=os.getenv("MCP_TRANSPORT", "stdio"))
    s.add_argument("--host", default=os.getenv("MCP_HOST", "0.0.0.0"))
    s.add_argument("--port", type=int, default=int(os.getenv("MCP_PORT", "8000")))

    ss = sub.add_parser("save-session", help="log in once in a visible browser and save the session")
    ss.add_argument("--output", default=str(SESSION_FILE))

    c = sub.add_parser("crawl", help="run a crawl directly (same engine as crawl_contacts)")
    c.add_argument("--url", required=True)
    c.add_argument("--output", default="contacts.json")
    c.add_argument("--limit", type=int, default=0)
    c.add_argument("--max-seconds", type=int, default=0)
    c.add_argument("--start", type=int, default=1)
    c.add_argument("--num-pages", type=int, default=3)
    c.add_argument("--page-size", type=int, default=20)
    c.add_argument("--continuous", action="store_true")
    c.add_argument("--max-batches", type=int, default=0)
    c.add_argument("--headed", action="store_true")
    c.add_argument("--timeout", type=int, default=30)
    c.add_argument("--max-retries", type=int, default=3)
    c.add_argument("--retry-delay", type=int, default=60)
    c.add_argument("--exponential-backoff", action="store_true")

    a = ap.parse_args()
    # stdout is the MCP channel in stdio mode - log to stderr
    logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), stream=sys.stderr,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if a.cmd == "serve":
        from . import server
        ensure_dirs()
        server.serve_stdio() if a.transport == "stdio" else server.serve_http(a.host, a.port)
    elif a.cmd == "save-session":
        asyncio.run(_save_session(a.output))
    else:
        asyncio.run(_crawl(a))


if __name__ == "__main__":
    main()
