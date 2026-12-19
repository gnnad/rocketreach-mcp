"""MCP server: one blocking tool that crawls RocketReach and returns the contacts."""
import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional

from mcp.server.fastmcp import Context, FastMCP

from . import crawler
from .config import AUTH_TOKEN, SESSION_FILE, ensure_dirs
from .filters import SearchFilters, build_search_url
from .runner import run_crawl

log = logging.getLogger("rocketreach_mcp")


def _find_skills_dir() -> Path:
    here = Path(__file__).resolve().parent
    # packaged copy (wheel) first, then the repo checkout / Docker /app
    for candidate in (here / "skills" / "rocketreach-search",
                      here.parents[1] / "skills" / "rocketreach-search",
                      Path.cwd() / "skills" / "rocketreach-search",
                      Path("/app") / "skills" / "rocketreach-search"):
        if (candidate / "SKILL.md").is_file():
            return candidate
    log.warning("rocketreach-search skill files not found; filter guide tools will be empty")
    return here / "skills" / "rocketreach-search"


_SKILLS_DIR = _find_skills_dir()

mcp = FastMCP(
    "rocketreach",
    instructions=(
        "crawl_contacts crawls RocketReach people-search results using structured `filters` "
        "(location, role, department, management_levels, industry, grade) or an explicit `url`, "
        "up to `limit` contacts (default 100), and returns the contacts when done (or the contacts "
        "gathered so far if it fails / hits max_seconds; check `status` and `next_start` to continue). "
        "Before building `filters`, call `get_filter_values` to get the exact accepted values "
        "(location presets such as US states / metro areas like 'NY > New York Area', countries, "
        "industries, departments, management levels, grades); pass `field` and/or `search` "
        "(e.g. field='location', search='Chicago') to keep the answer short. "
        "The same content is also available as the resources `rocketreach://skill` and "
        "`rocketreach://filters` and the prompt `rocketreach_search`. "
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
    return _read_skill_file("SKILL.md")


def _read_skill_file(name: str) -> str:
    path = _SKILLS_DIR / name
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return f"(missing skill file: {path})"


FilterField = Literal["location", "industry", "department", "management_levels", "grade"]
_BACKTICKED = re.compile(r"`([^`]+)`")


def _filter_sections() -> Dict[str, str]:
    """Split references/filters.md into one section per `## field` heading."""
    sections: Dict[str, str] = {}
    current = None
    buf: List[str] = []
    for line in _read_skill_file("references/filters.md").splitlines():
        m = re.match(r"^## `([^`]+)`", line)
        if m:
            if current:
                sections[current] = "\n".join(buf).strip()
            current, buf = m.group(1), [line]
        elif current:
            buf.append(line)
    if current:
        sections[current] = "\n".join(buf).strip()
    return sections


def _search_section(text: str, term: str) -> List[Dict[str, str]]:
    """Values in a section that contain `term` (case-insensitive), with their sub-group."""
    term = term.lower()
    group = ""
    hits: List[Dict[str, str]] = []
    for line in text.splitlines():
        if line.startswith("### "):
            group = line[4:].strip()
            continue
        values = _BACKTICKED.findall(line) if (line.startswith("- ") or line.startswith("`")) else []
        if line.startswith("- "):
            values = values[:1]   # "- `A` — description": only the value itself
        for v in values:
            if term in v.lower() or (group and term in group.lower()):
                hits.append({"value": v, "group": group})
    return hits


@mcp.prompt(name="rocketreach_search")
def rocketreach_search_prompt() -> str:
    """How to build `filters` for crawl_contacts, with every accepted preset value."""
    return _read_skill_file("SKILL.md") + "\n\n" + _read_skill_file("references/filters.md")


@mcp.tool()
def get_filter_values(field: Optional[FilterField] = None, search: Optional[str] = None) -> Dict[str, Any]:
    """Return the accepted values for crawl_contacts `filters` - call this before crawling.

    - No arguments: the usage guide plus the list of fields (no long value lists).
    - field: one of location, industry, department, management_levels, grade -> all values of that
      field (location = US states like 'California, US', metro areas like 'IL > Chicago Area',
      Canadian provinces/metros, countries by continent; free text like 'New York, NY' also works).
    - search: case-insensitive substring, e.g. 'chicago', 'legal', 'bank' -> only matching values
      (across all fields, or within `field` if given). Use the returned `value` verbatim in filters.
    `role` (job title), `keyword` and `employer` are free text and have no preset list.
    """
    sections = _filter_sections()
    if field is not None and field not in sections:
        return {"error": f"unknown field {field!r}", "fields": sorted(sections)}
    if search:
        targets = [field] if field else list(sections)
        matches = {f: hits for f in targets if (hits := _search_section(sections[f], search))}
        result: Dict[str, Any] = {"search": search, "matches": matches}
        if not matches:
            result["hint"] = ("no preset matches; location accepts free text such as 'Chicago, IL', "
                              "try a shorter term, or call with only `field` to see every value")
        return result
    if field:
        return {"field": field, "values": sections[field]}
    return {"guide": _read_skill_file("SKILL.md"), "fields": sorted(sections),
            "next": "call get_filter_values(field=...) or get_filter_values(search=...) for the values"}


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

    Provide `filters` (preferred) or a raw RocketReach `url`. Call `get_filter_values` first to get
    the exact preset strings (e.g. location 'IL > Chicago Area', industry names).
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
