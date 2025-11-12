from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, StreamingResponse, JSONResponse
from datetime import datetime
from html import escape
import io
import json
import os
import uvicorn

app = FastAPI()

# Persistent store (shared across all clients via client_id)
BASE_DIR = os.path.dirname(__file__)
LOG_FILE = os.path.join(BASE_DIR, "llm_crawls.json")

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
        return x_forwarded_for.split(",")[0].strip()
    return request.client.host


def match_llm_bot(user_agent: str) -> str | None:
    if not user_agent:
        return None
    lower = user_agent.lower()
    for key, name in LLM_BOTS.items():
        if key.lower() in lower:
            return name
    return None


def load_events() -> list[dict]:
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, list):
                return data
        except json.JSONDecodeError:
            return []
    return []


def append_event(event: dict) -> None:
    data = load_events()
    data.append(event)
    with open(LOG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# 1x1 transparent GIF bytes
PIXEL_BYTES = (
    b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"
)


@app.get("/pixel.gif")
async def pixel(request: Request, client_id: str, page: str = ""):
    """Tracking pixel endpoint.
    - Logs ALL requests (both LLM bots and normal users)
    - Stores timestamp, client_id, page, ip, ua, visitor_type, bot_name (if LLM), and full URL
    Always returns a 1x1 transparent GIF.
    """
    user_agent = request.headers.get("User-Agent", "")
    ip = get_client_ip(request)
    bot_name = match_llm_bot(user_agent)
    
    # Determine visitor type
    visitor_type = "LLM Bot" if bot_name else "Normal User"

    # Log ALL events (both LLM bots and normal users)
    event = {
        "timestamp": datetime.utcnow().isoformat(),
        "client_id": client_id,
        "page": page,
        "ip": ip,
        "user_agent": user_agent,
        "visitor_type": visitor_type,
        "bot_name": bot_name if bot_name else None,
        "url": str(request.url),
    }
    append_event(event)

    headers = {
        "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
        "Pragma": "no-cache",
        "Expires": "0",
    }
    return StreamingResponse(io.BytesIO(PIXEL_BYTES), media_type="image/gif", headers=headers)


@app.get("/events.json")
async def events(client_id: str | None = None, ip: str | None = None, visitor_type: str | None = None):
    """Return raw events, optionally filtered by client_id, ip, and/or visitor_type."""
    data = load_events()
    if client_id:
        data = [e for e in data if e.get("client_id") == client_id]
    if ip:
        data = [e for e in data if e.get("ip") == ip]
    if visitor_type:
        data = [e for e in data if e.get("visitor_type") == visitor_type]
    return JSONResponse(data)


@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, client_id: str | None = None, ip: str | None = None, visitor_type: str | None = None):
    """Sleek dashboard to visualize tracked LLM bot crawls and normal user visits.
    Filters: client_id, ip, visitor_type.
    """
    all_events = load_events()
    viewer_ip = get_client_ip(request)

    # Filtered views
    filtered = [e for e in all_events if 
                (client_id is None or e.get("client_id") == client_id) and 
                (ip is None or e.get("ip") == ip) and
                (visitor_type is None or e.get("visitor_type") == visitor_type)]

    total_events = len(all_events)
    unique_clients = len({e.get("client_id") for e in all_events})
    unique_ips = len({e.get("ip") for e in all_events})
    unique_bots = len({e.get("bot_name") for e in all_events if e.get("bot_name")})
    
    # Count by visitor type
    llm_bot_events = [e for e in all_events if e.get("visitor_type") == "LLM Bot"]
    normal_user_events = [e for e in all_events if e.get("visitor_type") == "Normal User"]
    llm_bot_count = len(llm_bot_events)
    normal_user_count = len(normal_user_events)

    # Aggregations
    def count_by(items: list[dict], key: str) -> dict:
        counts: dict = {}
        for e in items:
            k = e.get(key)
            counts[k] = counts.get(k, 0) + 1
        return counts

    bot_counts = count_by([e for e in all_events if e.get("bot_name")], "bot_name")
    visitor_type_counts = count_by(all_events, "visitor_type")
    client_counts = count_by(all_events, "client_id")
    ip_counts = count_by(all_events, "ip")
    page_counts = count_by(all_events, "page")

    def top_n(d: dict, n: int = 5):
        return sorted(d.items(), key=lambda kv: kv[1], reverse=True)[:n]

    top_bots = top_n(bot_counts)
    top_visitor_types = top_n(visitor_type_counts)
    top_clients = top_n(client_counts)
    top_ips = top_n(ip_counts)
    top_pages = top_n(page_counts)

    recent_events = list(reversed(all_events))[:20]
    recent_filtered = list(reversed(filtered))[:20]
    
    # Build selected attributes for dropdown
    llm_bot_selected = 'selected' if visitor_type == "LLM Bot" else ''
    normal_user_selected = 'selected' if visitor_type == "Normal User" else ''

    def render_kv_badges(items):
        if not items:
            return "<div class='empty'>None</div>"
        chips = []
        for key, count in items:
            chips.append(
                f"<span class='chip' title='{escape(str(key))}'><span class='chip-key'>{escape(str(key))}</span><span class='chip-count'>{count}</span></span>"
            )
        return "".join(chips)

    def render_events_table(events: list[dict]):
        if not events:
            return "<div class='empty'>No events</div>"
        rows = []
        for e in events:
            ts = e.get("timestamp", "") or ""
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

            visitor_type = e.get("visitor_type", "Unknown")
            bot_name = e.get("bot_name")
            is_llm_bot = visitor_type == "LLM Bot"
            
            # Different badge styling for LLM bots vs normal users
            if is_llm_bot and bot_name:
                badge_class = "badge badge-bot"
                badge_text = escape(bot_name)
            elif is_llm_bot:
                badge_class = "badge badge-bot"
                badge_text = "LLM Bot"
            else:
                badge_class = "badge badge-user"
                badge_text = "Normal User"
            
            rows.append(
                (
                    """
                <tr>
                  <td>{date}</td>
                  <td>{time}</td>
                  <td><span class='{badge_class}'>{badge_text}</span></td>
                  <td>{client}</td>
                  <td>{ip}</td>
                  <td title="{url_full}">{url_cell}</td>
                  <td title="{ua}">{ua_short}</td>
                </tr>
                """.format(
                        date=escape(date_part),
                        time=escape(time_part),
                        badge_class=badge_class,
                        badge_text=badge_text,
                        client=escape(e.get("client_id", "")),
                        ip=escape(e.get("ip", "")),
                        url_full=escape(url_full),
                        url_cell=(f"<a class='link' href=\"{escape(url_full)}\" target=\"_blank\" rel=\"noopener\">{escape(url_short)}</a>" if url_full else "—"),
                        ua=escape(e.get("user_agent", "")),
                        ua_short=escape(e.get("user_agent", ""))[:100] + ("…" if len(e.get("user_agent", "")) > 100 else ""),
                    )
                )
            )
        return f"""
        <div class='table-wrap'>
          <table class='table'>
            <thead>
              <tr>
                <th>Date</th>
                <th>Time</th>
                <th>Visitor Type</th>
                <th>Client</th>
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
      <title>LLM Bot Pixel Tracker</title>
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
        .col-3 {{ grid-column: span 3; }}
        .col-4 {{ grid-column: span 4; }}
        .col-6 {{ grid-column: span 6; }}
        .col-8 {{ grid-column: span 8; }}
        .col-12 {{ grid-column: span 12; }}
        @media (max-width: 900px) {{ .col-3, .col-4, .col-6, .col-8, .col-12 {{ grid-column: span 12; }} }}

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

        .badge {{ padding: 4px 8px; border-radius: 999px; font-size: 12px; }}
        .badge-bot {{ background: rgba(106,163,255,0.12); color: var(--accent); border: 1px solid rgba(106,163,255,0.28); }}
        .badge-user {{ background: rgba(76,175,80,0.12); color: #4caf50; border: 1px solid rgba(76,175,80,0.28); }}

        .table-wrap {{ overflow: auto; margin-top: 8px; }}
        table.table {{ width: 100%; border-collapse: collapse; font-size: 14px; table-layout: auto; }}
        .table th, .table td {{ border-bottom: 1px solid var(--border); padding: 10px 8px; text-align: left; vertical-align: top; }}
        .table thead th {{ color: var(--muted); font-weight: 600; font-size: 12px; text-transform: uppercase; letter-spacing: 0.6px; }}
        .table tbody tr {{ transition: background .15s ease; }}
        .table tbody tr:hover {{ background: rgba(255,255,255,0.03); }}

        .empty {{ color: var(--muted); font-style: italic; padding: 6px 0; }}
        .row-gap {{ margin-top: 16px; }}
        .muted {{ color: var(--muted); }}
        .ip-form input, .ip-form select {{
          background: rgba(255,255,255,0.06); border: 1px solid var(--border); color: var(--text);
          padding: 10px 12px; border-radius: 10px; outline: none; min-width: 160px; transition: border-color .2s ease;
        }}
        .ip-form input:focus {{ border-color: #2a3a64; }}
        .ip-form button {{
          background: linear-gradient(180deg, #2a4780, #1d3566);
          border: 1px solid #2c4a86; color: #e7ecff; padding: 10px 14px; border-radius: 10px;
          cursor: pointer; transition: transform .05s ease, box-shadow .15s ease, filter .15s ease;
        }}
        .ip-form button:hover {{ filter: brightness(1.05); box-shadow: 0 6px 16px rgba(42,71,128,0.45); }}
        .ip-form button:active {{ transform: translateY(1px); }}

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
            <div class="title">LLM Bot Pixel Tracker</div>
            <div class="sub">Monitor LLM crawlers and normal users across clients via a simple tracking pixel</div>
          </div>
          <form class="ip-form" method="get" action="/">
            <div class="panel" style="display:flex; gap:8px; align-items:center; flex-wrap:wrap;">
              <div>
                <div class="muted" style="font-size:12px; text-transform:uppercase; letter-spacing:.6px;">Filters</div>
                <div class="muted" style="font-size:12px;">Your IP: {escape(viewer_ip or '')}</div>
              </div>
              <input type="text" name="client_id" value="{escape(client_id or '')}" placeholder="client_id" />
              <input type="text" name="ip" value="{escape(ip or '')}" placeholder="ip" />
              <select name="visitor_type">
                <option value="">All Visitors</option>
                <option value="LLM Bot" {llm_bot_selected}>LLM Bots Only</option>
                <option value="Normal User" {normal_user_selected}>Normal Users Only</option>
              </select>
              <button type="submit">Apply</button>
            </div>
          </form>
        </header>

        <div class="grid">
          <div class="col-3">
            <div class="panel stat">
              <div class="label">Total Events</div>
              <div class="value">{total_events}</div>
              <div class="muted">Clients: {unique_clients} • IPs: {unique_ips} • Bots: {unique_bots}</div>
            </div>
          </div>
          <div class="col-3">
            <div class="panel stat">
              <div class="label">LLM Bot Crawls</div>
              <div class="value" style="color: var(--accent);">{llm_bot_count}</div>
              <div class="muted">Bot crawler visits</div>
            </div>
          </div>
          <div class="col-3">
            <div class="panel stat">
              <div class="label">Normal User Visits</div>
              <div class="value" style="color: #4caf50;">{normal_user_count}</div>
              <div class="muted">Regular user visits</div>
            </div>
          </div>
          <div class="col-3">
            <div class="panel stat">
              <div class="label">Visitor Types</div>
              <div class="chips">{render_kv_badges(top_visitor_types)}</div>
            </div>
          </div>
          
          <div class="col-3">
            <div class="panel stat">
              <div class="label">Top Bots</div>
              <div class="chips">{render_kv_badges(top_bots) if top_bots else "<div class='empty'>None</div>"}</div>
            </div>
          </div>
          <div class="col-3">
            <div class="panel stat">
              <div class="label">Top Clients</div>
              <div class="chips">{render_kv_badges(top_clients)}</div>
            </div>
          </div>
          <div class="col-3">
            <div class="panel stat">
              <div class="label">Top IPs</div>
              <div class="chips">{render_kv_badges(top_ips)}</div>
            </div>
          </div>

          <div class="col-12 row-gap">
            <div class="panel stat">
              <div class="label">Top Pages</div>
              <div class="chips">{render_kv_badges(top_pages)}</div>
            </div>
          </div>

          <div class="col-12 row-gap">
            <div class="panel">
              <div class="label" style="margin-bottom:8px;">Recent Events (All)</div>
              {render_events_table(recent_events)}
            </div>
          </div>

          <div class="col-12 row-gap">
            <div class="panel">
              <div class="label" style="margin-bottom:8px;">Recent Events {"for client " + escape(client_id) if client_id else ("for IP " + escape(ip) if ip else "(use filters above)")}</div>
              {render_events_table(recent_filtered)}
            </div>
          </div>
        </div>

        <div class="row-gap" style="margin-top:20px;">
          <div class="panel">
            <div class="label" style="margin-bottom:8px;">How to embed pixel</div>
            <div class="muted">Replace CLIENT_ID with your identifier. The page URL will be included. Tracks both LLM bots and normal users.</div>
            <pre style="white-space:pre-wrap; color:#dfe6ff; background:rgba(255,255,255,0.04); border:1px solid var(--border); padding:12px; border-radius:10px; overflow:auto;">
&lt;script&gt;
  (function() {{
    var clientId = 'CLIENT_ID';
    var pixelUrl = 'http://localhost:8000/pixel.gif';
    var src = pixelUrl + '?client_id=' + encodeURIComponent(clientId) + '&page=' + encodeURIComponent(window.location.href);
    var i = new Image();
    i.src = src;
  }})();
&lt;/script&gt;
            </pre>
          </div>
        </div>

      </div>
    </body>
    </html>
    """

    return HTMLResponse(content=html)


if __name__ == "__main__":
    uvicorn.run(app, host="0.0.0.0", port=8000)


