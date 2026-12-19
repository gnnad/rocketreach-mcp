# rocketreach-mcp

MCP server that does what this command did in the Django project:

```
manage.py rocketreach_web crawl --session-file ... --num-pages 78 --page-size 50 --start 19 \
  --continuous --campaign-name "..." --url "https://rocketreach.co/person?..." --headless
```

It is Django-free and stateless: contacts are returned to the MCP client, nothing is stored.

## 1. Set up the session (once, on a machine with a screen)

```powershell
cd rocketreach-mcp
uv sync; uv run playwright install chromium
uv run rocketreach-mcp save-session --output rocketreach_session.json   # log in, press ENTER
```

(You can also reuse the existing `rocketreach_session.json` from the Django project.)

## 2. Run

**Local, stdio** (Claude Code / Claude Desktop):

```powershell
claude mcp add rocketreach -e RR_DATA_DIR=D:\rr-data -e RR_SESSION_FILE=D:\path\rocketreach_session.json `
  -- uv run --directory D:\Development\BKPlus\lawyer-crawling-system\rocketreach-mcp rocketreach-mcp serve
```

**Docker / new server, HTTP:**

```bash
cp .env.example .env            # set MCP_AUTH_TOKEN
docker compose up -d --build
# install the session into the volume (pick one)
docker cp rocketreach_session.json $(docker compose ps -q rocketreach-mcp):/data/rocketreach_session.json
#   ...or call the `upload_session` tool from the MCP client
claude mcp add --transport http rocketreach http://SERVER:8000/mcp --header "Authorization: Bearer <token>"
```

Put it behind TLS (Caddy/nginx) if it leaves a private network - the token and session cookies are credentials.
Endpoints: `/mcp` (streamable HTTP) and `/health`. `/mcp` needs the bearer token.

## Tools

| Tool | Purpose |
|---|---|
| `get_filter_values` | accepted filter values (location/metro presets, industries, departments...); `field` and `search` narrow it, e.g. `search="chicago"` -> `IL > Chicago Area` |
| `crawl_contacts` | crawl and **block until done**, returning the contacts |
| `check_session` | is the saved login still valid |
| `upload_session` | install a storage_state JSON on a remote server |

`crawl_contacts(filters, limit, url, start, num_pages, page_size, continuous, max_batches, max_seconds, headless, timeout, max_retries, retry_delay, exponential_backoff)`

Using structured `filters` (or pass a raw `url` instead):

```json
{
  "filters": {
    "location": "United States",
    "role": ["General Counsel", "Partner"],
    "industry": "Law Firms & Legal Services - General",
    "grade": "A"
  },
  "limit": 100
}
```

Supported `filters` keys: `location` (`geo[]`), `role` (`current_title[]`), `department` (`department[]`),
`management_levels` (`management_levels[]`), `industry` (`company_industry[]`), `grade` (`email_grade`: `A`, `A-`, `B`),
`keyword`, `employer` (`employer[]`). See [skills/rocketreach-search/SKILL.md](skills/rocketreach-search/SKILL.md)
and [skills/rocketreach-search/references/filters.md](skills/rocketreach-search/references/filters.md) for the full preset lists.

Or with an explicit URL:

```json
{"url": "https://rocketreach.co/person?...", "start": 19, "num_pages": 78, "page_size": 50, "continuous": true, "limit": 0}
```

Result: `status` (`completed` | `partial` | `failed`), `error`, `count`, `pages`, `batches`, `next_start`, `contacts`.
If anything fails midway the contacts gathered so far are still returned with `status: partial`;
pass `next_start` as `start` to resume. Nothing is persisted - if the client disconnects, the crawl's results are lost.

**Timeouts:** the call can run for hours. Progress notifications are sent every page (keeps clients that reset
their timeout on progress alive); also set `max_seconds` to fit your client/proxy limit (e.g. 1500) and loop on `next_start`.
Behind nginx/Caddy raise `proxy_read_timeout`. One crawl at a time; extra calls wait.

Without MCP: `uv run rocketreach-mcp crawl --url ... --start 19 --num-pages 78 --page-size 50 --continuous --output contacts.json`

## Behaviour differences from the Django command

- `--continuous` advances by `num_pages * page_size` per batch (the old code advanced by one page, re-crawling 77 of 78 pages each batch) and **ends** when a batch returns no contacts, or at `max_batches`.
- Contacts are de-duplicated by email within a call only (no database).
- Debug HTML/PNG snapshots go to `$RR_DATA_DIR/debug/`.
- Crawling consumes RocketReach lookup credits and may breach RocketReach's ToS.
