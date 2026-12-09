"""MCP server: one blocking tool that crawls RocketReach and returns the contacts."""
import asyncio
import json
import logging
import os
from pathlib import Path
from typing import Any, Dict, Optional

from mcp.server.fastmcp import Context, FastMCP

from . import crawler
from .config import AUTH_TOKEN, SESSION_FILE, ensure_dirs
from .filters import SearchFilters, build_search_url
from .runner import run_crawl

log = logging.getLogger("rocketreach_mcp")


def _find_skills_dir() -> Path:
    for base in (Path(__file__).resolve().parents[2], Path.cwd(), Path("/app")):
        candidate = base / "skills" / "rocketreach-search"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parents[2] / "skills" / "rocketreach-search"


_SKILLS_DIR = _find_skills_dir()

mcp = FastMCP(
    "rocketreach",
    instructions=(
        "crawl_contacts crawls RocketReach people-search results using structured `filters` "
        "(location, role, department, management_levels, industry, grade) or an explicit `url`, "
        "up to `limit` contacts (default 100), and returns the contacts when done (or the contacts "
        "gathered so far if it fails / hits max_seconds; check `status` and `next_start` to continue). "
        "Read the MCP resource `rocketreach://filters` for the full list of supported industry, "
        "department, management_levels, and location preset values. "
        "If the session is invalid, the operator must run `rocketreach-mcp save-session` "
        "and install the file (or call upload_session)."
    ),
)
_crawl_lock = asyncio.Lock()   # one RocketReach session -> one crawl at a time


@mcp.resource("rocketreach://filters", mime_type="text/markdown")
def get_filter_presets() -> str:
    """Full list of RocketReach preset values for industry, department, management_levels, location, and grade."""
    return (_SKILLS_DIR / "references" / "filters.md").read_text(encoding="utf-8")


@mcp.resource("rocketreach://skill", mime_type="text/markdown")
def get_search_skill() -> str:
    """Usage guide for choosing RocketReach search filters with crawl_contacts."""
    return (_SKILLS_DIR / "SKILL.md").read_text(encoding="utf-8")


@mcp.tool()
async def check_session() -> Dict[str, Any]:
    """Check that the saved RocketReach login session exists and is still valid."""
    if not SESSION_FILE.exists():
        return {"valid": False, "reason": f"no session file at {SESSION_FILE}"}
    valid = await crawler.check_session(str(SESSION_FILE))
    return {"valid": valid, "reason": None if valid else "session expired - run save-session again"}


@mcp.tool()
async def upload_session(storage_state_json: str) -> Dict[str, Any]:
    """Install a Playwright storage_state JSON (from `rocketreach-mcp save-session`) as the
    RocketReach session - for setting up a remote/Docker server without shell access."""
    try:
        data = json.loads(storage_state_json)
        if not isinstance(data, dict) or not data.get("cookies"):
            raise ValueError("missing 'cookies'")
    except (ValueError, TypeError) as e:
        return {"ok": False, "error": f"invalid storage_state: {e}"}
    ensure_dirs()
    SESSION_FILE.write_text(json.dumps(data), encoding="utf-8")
    try:
        os.chmod(SESSION_FILE, 0o600)
    except OSError:
        pass
    return {"ok": True, "cookies": len(data["cookies"]), "valid": await crawler.check_session(str(SESSION_FILE))}


@mcp.tool()
async def crawl_contacts(
    filters: Optional[SearchFilters] = None,
    limit: int = 100,
    url: Optional[str] = None,
    start: int = 1,
    num_pages: int = 3,
    page_size: int = 50,
    continuous: bool = True,
    max_batches: int = 0,
    max_seconds: int = 0,
    headless: bool = True,
    timeout: int = 30,
    max_retries: int = 3,
    retry_delay: int = 60,
    exponential_backoff: bool = False,
    ctx: Context = None,
) -> Dict[str, Any]:
    """Crawl RocketReach people-search results and return the contacts. Blocks until finished.

    Provide `filters` (preferred) or a raw RocketReach `url`:
    - filters: dict with any of:
      - location (geo[]): string or list, e.g. "United States", "New York, NY"
      - role (current_title[]): job title(s), e.g. "CEO", "General Counsel"
      - department (department[]): C-Suite, Product & Engineering, Finance, HR, Legal,
        Marketing, Health, Operations, Sales, Education
      - management_levels (management_levels[]): Founder/Owner, C-Level, Vice President, Head,
        Director, Manager, Senior, Individual Contributor, Entry, Intern, Volunteer
      - industry (company_industry[]): e.g. "Financial Services", "IT & Software", "Banking"
      - grade (email_grade): "A", "A-", or "B"
      - keyword, employer: optional extra filters
    - limit: maximum number of unique contacts to retrieve (default 100; 0 = unlimited).
    - url: optional raw rocketreach.co/person?... URL (overrides `filters` if provided).

    start: record index to begin at (URL `start` param). Each batch crawls num_pages x page_size
    records. continuous: keep going batch after batch until `limit` is reached or a batch yields
    nothing (or max_batches, 0 = unlimited). max_seconds: hard time budget (0 = none).
    Result: status (completed | partial | failed), error, count, pages, batches, next_start (use as
    `start` to resume), contacts (de-duplicated by email). Only one crawl runs at a time; others wait.
    """
    if not SESSION_FILE.exists():
        return {"status": "failed", "error": "no RocketReach session - run save-session / upload_session",
                "count": 0, "contacts": []}

    if url:
        target_url = url
        if "rocketreach.co" not in target_url:
            return {"status": "failed", "error": "url must be a rocketreach.co search URL", "count": 0, "contacts": []}
    elif filters is not None:
        try:
            target_url = build_search_url(filters)
        except ValueError as e:
            return {"status": "failed", "error": str(e), "count": 0, "contacts": []}
    else:
        return {"status": "failed", "error": "provide either `filters` or `url`", "count": 0, "contacts": []}

    if limit < 0:
        return {"status": "failed", "error": "limit must be >= 0 (0 = unlimited)", "count": 0, "contacts": []}
    if not (1 <= page_size <= 100 and num_pages >= 1 and start >= 1):
        return {"status": "failed", "error": "need 1<=page_size<=100, num_pages>=1, start>=1",
                "count": 0, "contacts": []}

    effective_page_size = min(page_size, limit) if 0 < limit < page_size else page_size

    async def progress(pages: int, msg: str) -> None:
        # keeps the HTTP request alive for clients that reset their timeout on progress
        if ctx is not None:
            try:
                await ctx.report_progress(pages, None, msg)
            except Exception:  # noqa: BLE001 - client may not have asked for progress
                pass

    async with _crawl_lock:
        return await run_crawl(
            target_url, start, num_pages, effective_page_size, continuous, max_batches, headless,
            timeout, max_retries, retry_delay, exponential_backoff, max_seconds, progress, limit=limit,
        )


# ---- HTTP transport with optional bearer auth -------------------------------------------
class _BearerAuth:
    def __init__(self, app, token: str) -> None:
        self.app, self.token = app, token

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/health":
            await send({"type": "http.response.start", "status": 200, "headers": [(b"content-type", b"text/plain")]})
            await send({"type": "http.response.body", "body": b"ok"})
            return
        if scope["type"] == "http" and self.token:
            if dict(scope["headers"]).get(b"authorization", b"").decode() != f"Bearer {self.token}":
                await send({"type": "http.response.start", "status": 401, "headers": [(b"content-type", b"text/plain")]})
                await send({"type": "http.response.body", "body": b"unauthorized"})
                return
        await self.app(scope, receive, send)


def serve_http(host: str, port: int) -> None:
    import uvicorn
    if not AUTH_TOKEN:
        log.warning("MCP_AUTH_TOKEN is not set - the HTTP endpoint is UNAUTHENTICATED")
    mcp.settings.host, mcp.settings.port = host, port
    uvicorn.run(_BearerAuth(mcp.streamable_http_app(), AUTH_TOKEN), host=host, port=port,
                log_level="info", timeout_keep_alive=3600)


def serve_stdio() -> None:
    mcp.run(transport="stdio")
