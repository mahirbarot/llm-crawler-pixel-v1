from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from datetime import datetime
import json
import os
from html import escape
import uvicorn

app = FastAPI()

# File to store logs
LOG_FILE = "llm_crawls.json"

# Known LLM crawler patterns
LLM_BOTS = {
    "GPTBot": "OpenAI GPTBot",
    "CCBot": "Common Crawl",
    "ClaudeBot": "Anthropic ClaudeBot",
    "Claude-Web": "Anthropic Claude-Web",
    "Google-Extended": "Google AI (Gemini)",
    "PerplexityBot": "Perplexity AI",
    "Amazonbot": "Amazon Bot (Potential AI)",
}

def get_client_ip(request: Request) -> str:
    """Best-effort client IP extraction (supports proxies)."""
    x_forwarded_for = request.headers.get("X-Forwarded-For")
    if x_forwarded_for:
        # Take the first IP in the list
        return x_forwarded_for.split(",")[0].strip()
    return request.client.host

def log_bot_event(bot_name, ip, user_agent, url):
    """Log bot crawl event to JSON file."""
    event = {
        "timestamp": datetime.utcnow().isoformat(),
        "bot_name": bot_name,
        "ip": ip,
        "user_agent": user_agent,
        "url": url,
    }

    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r") as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError:
                data = []
    else:
        data = []

    data.append(event)

    with open(LOG_FILE, "w") as f:
        json.dump(data, f, indent=2)


def get_last_event():
    """Retrieve last crawl event."""
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r") as f:
            try:
                data = json.load(f)
                if data:
                    return data[-1]
            except json.JSONDecodeError:
                return None
    return None


def get_all_events():
    """Load all logged events from JSON file."""
    if os.path.exists(LOG_FILE):
        with open(LOG_FILE, "r") as f:
            try:
                data = json.load(f)
                if isinstance(data, list):
                    return data
            except json.JSONDecodeError:
                return []
    return []


@app.middleware("http")
async def detect_llm_bot(request: Request, call_next):
    """Middleware to detect LLM crawlers by User-Agent."""
    ua = request.headers.get("User-Agent", "")
    ip = get_client_ip(request)

    bot_name = None
    for key, name in LLM_BOTS.items():
        if key.lower() in ua.lower():
            bot_name = name
            break

    if bot_name:
        log_bot_event(bot_name, ip, ua, str(request.url))

    response = await call_next(request)
    return response


@app.get("/", response_class=HTMLResponse)
async def index(request: Request, ip: str | None = None):
    """Display crawl stats with styling, plus data filtered by IP (viewer or query)."""
    all_events = get_all_events()
    last_event = all_events[-1] if all_events else None

    # Determine which IP to highlight: query param overrides viewer's IP
    viewer_ip = get_client_ip(request)
    focus_ip = (ip or viewer_ip) if (ip or viewer_ip) else None

    events_for_focus_ip = [e for e in all_events if focus_ip and e.get("ip") == focus_ip]

    total_events = len(all_events)
    unique_ips = len({e.get("ip") for e in all_events})
    unique_bots = len({e.get("bot_name") for e in all_events})

    # Aggregate counts by bot and by IP
    bot_counts = {}
    ip_counts = {}
    for e in all_events:
        bot_counts[e.get("bot_name")] = bot_counts.get(e.get("bot_name"), 0) + 1
        ip_counts[e.get("ip")] = ip_counts.get(e.get("ip"), 0) + 1

    top_bots = sorted(bot_counts.items(), key=lambda kv: kv[1], reverse=True)[:5]
    top_ips = sorted(ip_counts.items(), key=lambda kv: kv[1], reverse=True)[:5]

    recent_events = list(reversed(all_events))[:20]

    def render_kv_badges(items, kind):
        if not items:
            return "<div class='empty'>None</div>"
        chips = []
        for key, count in items:
            chips.append(
                f"<span class='chip' title='{escape(str(key))}'><span class='chip-key'>{escape(str(key))}</span><span class='chip-count'>{count}</span></span>"
            )
        return "".join(chips)

    def render_events_table(events):
        if not events:
            return "<div class='empty'>No events</div>"
        rows = []
        for e in events:
            ts = e.get("timestamp", "") or ""
            # Split into date and time (UTC)
            if "T" in ts:
                date_part, time_part = ts.split("T", 1)
            else:
                date_part, time_part = ts, ""
            if "." in time_part:
                time_part = time_part.split(".", 1)[0]
            time_part = (time_part or "").replace("Z", "").strip()
            if time_part:
                time_part = f"{time_part} UTC"

            url_full = e.get("url", "") or ""
            url_short = (url_full[:60] + ("…" if len(url_full) > 60 else "")) if url_full else "—"

            rows.append(
                """
                <tr>
                  <td>{date}</td>
                  <td>{time}</td>
                  <td><span class='badge'>{bot}</span></td>
                  <td>{ip}</td>
                  <td title="{url_full}">{url_cell}</td>
                  <td title="{ua}">{ua_short}</td>
                </tr>
                """.format(
                    date=escape(date_part),
                    time=escape(time_part),
                    bot=escape(e.get("bot_name", "Unknown")),
                    ip=escape(e.get("ip", "")),
                    url_full=escape(url_full),
                    url_cell=(f"<a class='link' href=\"{escape(url_full)}\" target=\"_blank\" rel=\"noopener\">{escape(url_short)}</a>" if url_full else "—"),
                    ua=escape(e.get("user_agent", "")),
                    ua_short=escape(e.get("user_agent", ""))[:100] + ("…" if len(e.get("user_agent", "")) > 100 else ""),
                )
            )
        return f"""
        <div class='table-wrap'>
          <table class='table'>
            <thead>
              <tr>
                <th>Date</th>
                <th>Time</th>
                <th>Bot</th>
                <th>IP</th>
                <th>Visited URL</th>
                <th>User-Agent</th>
              </tr>
            </thead>
            <tbody>
              {''.join(rows)}
            </tbody>
          </table>
        </div>
        """

    html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
      <meta charset="utf-8" />
      <meta name="viewport" content="width=device-width, initial-scale=1" />
      <title>LLM Bot Tracker</title>
      <style>
        :root {{
          --bg: #0b0f19;
          --panel: #0f1422;
          --panel-2: #0d1220;
          --text: #e9ecf2;
          --muted: #aab3c9;
          --accent: #6aa3ff;
          --accent-2: #9bb7ff;
          --border: #202a43;
          --shadow: rgba(0,0,0,0.35);
        }}
        * {{ box-sizing: border-box; }}
        body {{
          margin: 0;
          font-family: ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, Ubuntu, Cantarell, Noto Sans, Arial, "Apple Color Emoji", "Segoe UI Emoji";
          background: var(--bg);
          color: var(--text);
          line-height: 1.5;
        }}
        .container {{
          max-width: 1100px;
          margin: 0 auto;
          padding: 28px 18px 44px;
          animation: fadeIn .4s ease-out;
        }}
        header {{
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 16px;
          margin-bottom: 18px;
        }}
        .title {{
          font-size: 24px;
          font-weight: 700;
          letter-spacing: 0.2px;
          background: linear-gradient(90deg, #ffffff, #c9d6ff);
          -webkit-background-clip: text;
          background-clip: text;
          color: transparent;
        }}
        .sub {{ color: var(--muted); font-size: 14px; margin-top: 4px; }}
        .panel {{
          background: linear-gradient(180deg, var(--panel), var(--panel-2));
          border: 1px solid var(--border);
          border-radius: 14px;
          padding: 16px;
          box-shadow: 0 10px 26px var(--shadow);
          transition: box-shadow .2s ease, transform .2s ease, border-color .2s ease;
        }}
        .panel:hover {{
          box-shadow: 0 14px 36px rgba(0,0,0,0.45);
          border-color: #2a3a64;
          transform: translateY(-1px);
        }}
        .grid {{ display: grid; grid-template-columns: repeat(12, 1fr); gap: 16px; }}
        .col-4 {{ grid-column: span 4; }}
        .col-8 {{ grid-column: span 8; }}
        .col-12 {{ grid-column: span 12; }}
        @media (max-width: 900px) {{ .col-4, .col-8, .col-12 {{ grid-column: span 12; }} }}

        .stat {{ display: flex; flex-direction: column; gap: 6px; }}
        .stat .label {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: 0.8px; }}
        .stat .value {{ font-size: 20px; font-weight: 700; }}

        .chips {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 8px; }}
        .chip {{
          display: inline-flex; align-items: center; gap: 8px;
          background: rgba(255,255,255,0.04); border: 1px solid var(--border);
          border-radius: 999px; padding: 6px 10px;
          transition: border-color .2s ease, background .2s ease, transform .1s ease;
        }}
        .chip:hover {{ border-color: #2a3a64; background: rgba(255,255,255,0.06); transform: translateY(-1px); }}
        .chip-key {{ color: var(--text); max-width: 240px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }}
        .chip-count {{ background: rgba(106,163,255,0.12); color: var(--accent); border: 1px solid rgba(106,163,255,0.28); padding: 2px 8px; border-radius: 999px; font-size: 12px; }}

        .badge {{ background: rgba(106,163,255,0.12); color: var(--accent); border: 1px solid rgba(106,163,255,0.28); padding: 4px 8px; border-radius: 999px; font-size: 12px; }}

        .table-wrap {{ overflow: auto; margin-top: 8px; }}
        table.table {{ width: 100%; border-collapse: collapse; font-size: 14px; table-layout: auto; }}
        .table th, .table td {{ border-bottom: 1px solid var(--border); padding: 10px 8px; text-align: left; vertical-align: top; }}
        .table thead th {{ color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: 0.6px; }}
        .table tbody tr {{ transition: background .15s ease; }}
        .table tbody tr:hover {{ background: rgba(255,255,255,0.03); }}

        .empty {{ color: var(--muted); font-style: italic; padding: 6px 0; }}

        .ip-focus {{ display: flex; align-items: center; justify-content: space-between; gap: 12px; }}
        .ip-form input {{
          background: rgba(255,255,255,0.06); border: 1px solid var(--border); color: var(--text);
          padding: 10px 12px; border-radius: 10px; outline: none; min-width: 220px; transition: border-color .2s ease;
        }}
        .ip-form input:focus {{ border-color: #2a3a64; }}
        .ip-form button {{
          background: linear-gradient(180deg, #2a4780, #1d3566);
          border: 1px solid #2c4a86; color: #e7ecff; padding: 10px 14px; border-radius: 10px;
          cursor: pointer; transition: transform .05s ease, box-shadow .15s ease, filter .15s ease;
        }}
        .ip-form button:hover {{ filter: brightness(1.05); box-shadow: 0 6px 16px rgba(42,71,128,0.45); }}
        .ip-form button:active {{ transform: translateY(1px); }}
        .link {{ color: var(--accent-2); text-decoration: none; }}
        .link:hover {{ text-decoration: underline; }}
        .muted {{ color: var(--muted); }}
        .row-gap {{ margin-top: 16px; }}

        @keyframes fadeIn {{
          from {{ opacity: 0; transform: translateY(2px); }}
          to {{ opacity: 1; transform: translateY(0); }}
        }}
      </style>
    </head>
    <body>
      <div class="container">
        <header>
          <div>
            <div class="title">LLM Bot Tracker by UCI-IN</div>
            <div class="sub">Monitor known LLM crawlers by User-Agent and IP</div>
          </div>
          <form class="ip-form" method="get" action="/">
            <div class="ip-focus panel">
              <div>
                <div class="muted" style="font-size:12px; text-transform:uppercase; letter-spacing:.6px;">Focus IP</div>
                <div style="font-weight:600;">{escape(focus_ip or '') or '—'}</div>
                <div class="muted" style="font-size:12px;">Your IP: {escape(viewer_ip or '')}</div>
              </div>
              <div style="display:flex; gap:8px; align-items:center;">
                <input type="text" name="ip" value="{escape(focus_ip or '')}" placeholder="Enter IP to filter" />
                <button type="submit">Filter</button>
              </div>
            </div>
          </form>
        </header>

        <div class="grid">
          <div class="col-4">
            <div class="panel stat">
              <div class="label">Total Events</div>
              <div class="value">{total_events}</div>
              <div class="muted">Unique IPs: {unique_ips} • Bots: {unique_bots}</div>
            </div>
          </div>
          <div class="col-4">
            <div class="panel stat">
              <div class="label">Top Bots</div>
              <div class="chips">{render_kv_badges(top_bots, 'bot')}</div>
            </div>
          </div>
          <div class="col-4">
            <div class="panel stat">
              <div class="label">Top IPs</div>
              <div class="chips">{render_kv_badges(top_ips, 'ip')}</div>
            </div>
          </div>

          <div class="col-12 row-gap">
            <div class="panel">
              <div class="label" style="margin-bottom:8px;">Latest Event</div>
              {render_events_table([last_event]) if last_event else '<div class="empty">No events yet</div>'}
            </div>
          </div>

          <div class="col-12 row-gap">
            <div class="panel">
              <div class="label" style="margin-bottom:8px;">Recent Events</div>
              {render_events_table(recent_events)}
            </div>
          </div>

          <div class="col-12 row-gap">
            <div class="panel">
              <div class="label" style="margin-bottom:8px;">Events for IP {escape(focus_ip or '—')}</div>
              {render_events_table(list(reversed(events_for_focus_ip))[:20]) if focus_ip else '<div class="empty">Provide an IP or use your own to see details here</div>'}
            </div>
          </div>
        </div>
      </div>
    </body>
    </html>
    """

    return HTMLResponse(content=html)


