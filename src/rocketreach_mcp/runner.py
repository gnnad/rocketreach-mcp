"""Run a (possibly multi-batch) crawl and collect contacts in memory. Never raises: on any
failure it returns what was crawled so far."""
import asyncio
import logging
import random
import time
from typing import Any, Awaitable, Callable, Dict, List, Optional
from urllib.parse import parse_qs, urlencode, urlparse

from . import crawler
from .config import SESSION_FILE
from .titles import normalize_title_to_category

log = logging.getLogger("rocketreach_mcp.runner")
Progress = Callable[[int, str], Awaitable[None]]


def _with_paging(url: str, start: int, page_size: int) -> str:
    p = urlparse(url)
    q = parse_qs(p.query)
    q["start"], q["pageSize"] = [str(start)], [str(page_size)]
    return f"{p.scheme}://{p.netloc}{p.path}?{urlencode(q, doseq=True)}"


async def run_crawl(url: str, start: int, num_pages: int, page_size: int, continuous: bool,
                    max_batches: int, headless: bool, timeout: int, max_retries: int,
                    retry_delay: int, exponential_backoff: bool, max_seconds: int,
                    progress: Optional[Progress] = None, limit: int = 0) -> Dict[str, Any]:
    contacts: Dict[str, Dict[str, Any]] = {}   # de-duplicated by email
    state = {"status": "completed", "error": None, "pages": 0, "batches": 0, "next_start": start}
    deadline = time.monotonic() + max_seconds if max_seconds > 0 else None
    timed_out = lambda: deadline is not None and time.monotonic() >= deadline  # noqa: E731
    limit_reached = lambda: limit > 0 and len(contacts) >= limit  # noqa: E731
    should_stop = lambda: timed_out() or limit_reached()  # noqa: E731

    async def on_page(page_number: int, page_contacts: List[Dict[str, Any]]) -> None:
        for c in page_contacts:
            if limit_reached():
                break
            email = (c.get("email") or "").strip().lower()
            if email and email != "n/a" and email not in contacts:
                c["email"] = email
                c["title_category"] = normalize_title_to_category(c.get("title") or "")
                contacts[email] = c
        state["pages"] += 1
        if progress:
            await progress(state["pages"], f"batch {state['batches']} page {page_number}: {len(contacts)} contacts so far")

    try:
        while True:
            state["batches"] += 1
            state["next_start"] = start
            before = state["pages"]
            result: Dict[str, Any] = {}
            for attempt in range(max_retries):
                result = await crawler.crawl_rocketreach_web(
                    _with_paging(url, start, page_size), headless, num_pages, page_size, timeout,
                    start, str(SESSION_FILE), on_page=on_page, should_stop=should_stop)
                if result["success"] or should_stop():
                    break
                log.warning("batch %s attempt %s failed: %s", state["batches"], attempt + 1, result.get("error"))
                if attempt + 1 < max_retries:
                    await asyncio.sleep(retry_delay * (2 ** attempt if exponential_backoff else 1))
            if limit_reached():
                break
            if timed_out():
                state["status"] = "partial"
                state["error"] = f"stopped at max_seconds={max_seconds}"
                break
            if not result.get("success"):
                state["status"], state["error"] = "partial", result.get("error", "unknown error")
                break
            start += num_pages * page_size
            state["next_start"] = start
            if not continuous or state["pages"] == before or (max_batches and state["batches"] >= max_batches):
                break
            await asyncio.sleep(random.randint(10, 30))
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001
        log.exception("crawl crashed")
        state["status"], state["error"] = "partial", str(e)

    if state["status"] == "partial" and not contacts:
        state["status"] = "failed"
    return {**state, "count": len(contacts), "contacts": list(contacts.values())}
