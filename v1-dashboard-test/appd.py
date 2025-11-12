from fastapi import FastAPI, Request, Query
from fastapi.responses import HTMLResponse, JSONResponse
from datetime import datetime, timedelta
import json
import os
from html import escape
import ipaddress
import requests
from typing import Optional, Dict, Any
import asyncio
from collections import defaultdict, Counter
import re

app = FastAPI()

# File to store logs
LOG_FILE = "llm_crawls.json"
GEO_CACHE_FILE = "geo_cache.json"

# Enhanced LLM crawler patterns with more comprehensive detection
LLM_BOTS = {
    "GPTBot": "OpenAI GPTBot",
    "ChatGPT": "OpenAI ChatGPT",
    "CCBot": "Common Crawl",
    "ClaudeBot": "Anthropic ClaudeBot", 
    "Claude-Web": "Anthropic Claude-Web",
    "Google-Extended": "Google AI (Gemini)",
    "GoogleBot-AI": "Google Bard/Gemini",
    "PerplexityBot": "Perplexity AI",
    "Amazonbot": "Amazon Bot",
    "MetaAI": "Meta AI",
    "BingBot": "Microsoft Bing AI",
    "YouBot": "You.com AI",
    "PhindBot": "Phind AI",
    "AnthropicAI": "Anthropic AI",
    "cohere": "Cohere AI",
    "AI2Bot": "Allen Institute AI",
    "FacebookBot": "Facebook AI",
    "Bytespider": "ByteDance AI",
    "facebookexternalhit": "Facebook Crawler"
}

# IP ranges for major cloud providers and AI companies
CLOUD_RANGES = {
    "OpenAI": ["20.15.240.64/26", "40.83.2.64/26"],
    "Google": ["8.8.8.0/24", "8.8.4.0/24", "66.249.64.0/19", "64.233.160.0/19"],
    "Amazon AWS": ["54.239.0.0/16", "52.95.0.0/16", "3.0.0.0/8"],
    "Microsoft Azure": ["13.64.0.0/11", "20.0.0.0/8", "40.64.0.0/10"],
    "Anthropic": ["35.160.0.0/16", "52.32.0.0/16"],
    "Meta": ["31.13.24.0/21", "31.13.64.0/18", "66.220.144.0/20"]
}

def get_client_ip(request: Request) -> str:
    """Enhanced client IP extraction with better proxy support."""
    forwarded_ips = [
        request.headers.get("X-Forwarded-For"),
        request.headers.get("X-Real-IP"),
        request.headers.get("CF-Connecting-IP"),  # Cloudflare
        request.headers.get("X-Client-IP")
    ]
    
    for header in forwarded_ips:
        if header:
            ip = header.split(",")[0].strip()
            if ip and ip != "unknown":
                return ip
    
    return request.client.host

def detect_cloud_provider(ip: str) -> Optional[str]:
    """Detect if IP belongs to a known cloud provider."""
    try:
        ip_obj = ipaddress.ip_address(ip)
        for provider, ranges in CLOUD_RANGES.items():
            for ip_range in ranges:
                if ip_obj in ipaddress.ip_network(ip_range, strict=False):
                    return provider
    except (ipaddress.AddressValueError, ValueError):
        pass
    return None

def get_geo_info(ip: str) -> Dict[str, Any]:
    """Get geographical information for IP using free API with caching."""
    cache = load_geo_cache()
    
    if ip in cache:
        return cache[ip]
    
    try:
        # Using ip-api.com (free, no key required)
        response = requests.get(f"http://ip-api.com/json/{ip}", timeout=5)
        if response.status_code == 200:
            data = response.json()
            if data.get("status") == "success":
                geo_info = {
                    "country": data.get("country", "Unknown"),
                    "region": data.get("regionName", "Unknown"),
                    "city": data.get("city", "Unknown"),
                    "lat": data.get("lat"),
                    "lon": data.get("lon"),
                    "isp": data.get("isp", "Unknown"),
                    "org": data.get("org", "Unknown"),
                    "timezone": data.get("timezone", "Unknown")
                }
                cache[ip] = geo_info
                save_geo_cache(cache)
                return geo_info
    except Exception:
        pass
    
    # Fallback data
    fallback = {
        "country": "Unknown",
        "region": "Unknown", 
        "city": "Unknown",
        "lat": None,
        "lon": None,
        "isp": "Unknown",
        "org": "Unknown",
        "timezone": "Unknown"
    }
    cache[ip] = fallback
    save_geo_cache(cache)
    return fallback

def load_geo_cache() -> Dict[str, Any]:
    """Load geographical cache from file."""
    if os.path.exists(GEO_CACHE_FILE):
        try:
            with open(GEO_CACHE_FILE, "r") as f:
                return json.load(f)
        except (json.JSONDecodeError, FileNotFoundError):
            pass
    return {}

def save_geo_cache(cache: Dict[str, Any]):
    """Save geographical cache to file."""
    with open(GEO_CACHE_FILE, "w") as f:
        json.dump(cache, f, indent=2)

def enhanced_bot_detection(user_agent: str, ip: str) -> Optional[str]:
    """Enhanced bot detection with multiple signals."""
    ua_lower = user_agent.lower()
    
    # Direct user-agent matching
    for key, name in LLM_BOTS.items():
        if key.lower() in ua_lower:
            return name
    
    # Pattern-based detection for AI-related terms
    ai_patterns = [
        r'chatgpt', r'openai', r'gpt-?bot', r'claude', r'anthropic',
        r'gemini', r'bard', r'perplexity', r'cohere', r'ai2bot',
        r'llm', r'language.?model', r'assistant', r'copilot'
    ]
    
    for pattern in ai_patterns:
        if re.search(pattern, ua_lower):
            return f"AI Bot ({pattern.replace('?', '')})"
    
    # Cloud provider detection
    cloud_provider = detect_cloud_provider(ip)
    if cloud_provider and any(term in ua_lower for term in ['bot', 'crawler', 'spider', 'scraper']):
        return f"Potential AI Bot ({cloud_provider})"
    
    return None

def log_bot_event(bot_name: str, ip: str, user_agent: str, url: str, request: Request):
    """Enhanced logging with additional metadata."""
    geo_info = get_geo_info(ip)
    cloud_provider = detect_cloud_provider(ip)
    
    event = {
        "timestamp": datetime.utcnow().isoformat(),
        "bot_name": bot_name,
        "ip": ip,
        "user_agent": user_agent,
        "url": url,
        "referer": request.headers.get("Referer", ""),
        "method": request.method,
        "geo": geo_info,
        "cloud_provider": cloud_provider,
        "headers": {
            "accept": request.headers.get("Accept", ""),
            "accept_language": request.headers.get("Accept-Language", ""),
            "accept_encoding": request.headers.get("Accept-Encoding", ""),
            "connection": request.headers.get("Connection", ""),
            "cache_control": request.headers.get("Cache-Control", "")
        }
    }

    data = get_all_events()
    data.append(event)

    with open(LOG_FILE, "w") as f:
        json.dump(data, f, indent=2)

def get_all_events():
    """Load all logged events from JSON file."""
    if os.path.exists(LOG_FILE):
        try:
            with open(LOG_FILE, "r") as f:
                data = json.load(f)
                if isinstance(data, list):
                    return data
        except (json.JSONDecodeError, FileNotFoundError):
            pass
    return []

def analyze_events(events, days=7):
    """Comprehensive event analysis."""
    if not events:
        return {}
    
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    recent_events = [
        e for e in events 
        if datetime.fromisoformat(e.get("timestamp", "").replace("Z", "")) > cutoff_date
    ]
    
    # Basic stats
    total_events = len(events)
    recent_count = len(recent_events)
    unique_ips = len({e.get("ip") for e in events})
    unique_bots = len({e.get("bot_name") for e in events})
    
    # Geographic analysis
    countries = Counter()
    regions = Counter()
    cities = Counter()
    cloud_providers = Counter()
    
    for event in recent_events:
        geo = event.get("geo", {})
        countries[geo.get("country", "Unknown")] += 1
        regions[f"{geo.get('country', 'Unknown')} - {geo.get('region', 'Unknown')}"] += 1
        cities[f"{geo.get('city', 'Unknown')}, {geo.get('country', 'Unknown')}"] += 1
        
        if event.get("cloud_provider"):
            cloud_providers[event.get("cloud_provider")] += 1
    
    # Bot analysis
    bot_counts = Counter(e.get("bot_name") for e in recent_events)
    ip_counts = Counter(e.get("ip") for e in recent_events)
    
    # Time analysis
    hourly_counts = defaultdict(int)
    daily_counts = defaultdict(int)
    
    for event in recent_events:
        try:
            dt = datetime.fromisoformat(event.get("timestamp", "").replace("Z", ""))
            hourly_counts[dt.hour] += 1
            daily_counts[dt.strftime("%Y-%m-%d")] += 1
        except ValueError:
            continue
    
    return {
        "total_events": total_events,
        "recent_count": recent_count,
        "unique_ips": unique_ips,
        "unique_bots": unique_bots,
        "countries": countries.most_common(10),
        "regions": regions.most_common(10),
        "cities": cities.most_common(10),
        "cloud_providers": cloud_providers.most_common(5),
        "top_bots": bot_counts.most_common(10),
        "top_ips": ip_counts.most_common(10),
        "hourly_pattern": dict(hourly_counts),
        "daily_counts": dict(daily_counts)
    }

@app.middleware("http")
async def detect_llm_bot(request: Request, call_next):
    """Enhanced middleware for LLM bot detection."""
    ua = request.headers.get("User-Agent", "")
    ip = get_client_ip(request)
    
    bot_name = enhanced_bot_detection(ua, ip)
    
    if bot_name:
        log_bot_event(bot_name, ip, ua, str(request.url), request)
    
    response = await call_next(request)
    return response

@app.get("/", response_class=HTMLResponse)
async def dashboard(
    request: Request, 
    ip: Optional[str] = Query(None),
    days: int = Query(7, ge=1, le=30)
):
    """Enhanced dashboard with comprehensive analytics."""
    all_events = get_all_events()
    analysis = analyze_events(all_events, days)
    
    viewer_ip = get_client_ip(request)
    focus_ip = ip or viewer_ip
    
    # Get events for focused IP
    ip_events = [e for e in all_events if e.get("ip") == focus_ip] if focus_ip else []
    
    # Recent events for display
    recent_events = sorted(all_events, key=lambda x: x.get("timestamp", ""), reverse=True)[:50]
    
    def render_stat_card(title, value, subtitle="", icon="📊"):
        return f"""
        <div class="stat-card">
            <div class="stat-icon">{icon}</div>
            <div class="stat-content">
                <div class="stat-value">{value}</div>
                <div class="stat-title">{title}</div>
                {f'<div class="stat-subtitle">{subtitle}</div>' if subtitle else ''}
            </div>
        </div>
        """
    
    def render_chart_data(data, title, max_items=8):
        if not data:
            return "<div class='empty'>No data available</div>"
        
        items = data[:max_items]
        max_val = max(count for _, count in items) if items else 1
        
        chart_items = []
        for label, count in items:
            percentage = (count / max_val) * 100
            chart_items.append(f"""
            <div class="chart-item">
                <div class="chart-label" title="{escape(str(label))}">{escape(str(label)[:40])}</div>
                <div class="chart-bar-container">
                    <div class="chart-bar" style="width: {percentage}%"></div>
                    <div class="chart-value">{count}</div>
                </div>
            </div>
            """)
        
        return f"""
        <div class="chart">
            <div class="chart-title">{title}</div>
            <div class="chart-items">{''.join(chart_items)}</div>
        </div>
        """
    
    def render_events_table(events, max_events=20):
        if not events:
            return "<div class='empty'>No events recorded</div>"
        
        display_events = events[:max_events]
        rows = []
        
        for event in display_events:
            timestamp = event.get("timestamp", "")
            if "T" in timestamp:
                date_part, time_part = timestamp.split("T", 1)
                time_part = time_part.split(".")[0].replace("Z", "")
            else:
                date_part, time_part = timestamp, ""
            
            geo = event.get("geo", {})
            location = f"{geo.get('city', 'Unknown')}, {geo.get('country', 'Unknown')}"
            
            url = event.get("url", "")
            url_display = url[:60] + ("..." if len(url) > 60 else "")
            
            cloud_badge = ""
            if event.get("cloud_provider"):
                cloud_badge = f"<span class='cloud-badge'>{event.get('cloud_provider')}</span>"
            
            rows.append(f"""
            <tr>
                <td>{escape(date_part)}<br><small>{escape(time_part)} UTC</small></td>
                <td><span class='bot-badge'>{escape(event.get('bot_name', 'Unknown'))}</span></td>
                <td>
                    <div>{escape(event.get('ip', ''))}</div>
                    <small class='text-muted'>{escape(location)}</small>
                    {cloud_badge}
                </td>
                <td title="{escape(url)}">
                    <a href="{escape(url)}" target="_blank" class="url-link">{escape(url_display)}</a>
                </td>
                <td class='text-small' title="{escape(event.get('user_agent', ''))}">
                    {escape(event.get('user_agent', '')[:80])}...
                </td>
            </tr>
            """)
        
        return f"""
        <div class="table-container">
            <table class="events-table">
                <thead>
                    <tr>
                        <th>Date & Time</th>
                        <th>Bot</th>
                        <th>IP & Location</th>
                        <th>URL</th>
                        <th>User Agent</th>
                    </tr>
                </thead>
                <tbody>
                    {''.join(rows)}
                </tbody>
            </table>
        </div>
        """
    
    # Generate IP analysis if focused
    ip_analysis = ""
    if focus_ip and ip_events:
        ip_geo = ip_events[-1].get("geo", {}) if ip_events else {}
        ip_analysis = f"""
        <div class="panel">
            <h3>🎯 IP Analysis: {escape(focus_ip)}</h3>
            <div class="ip-details">
                <div class="ip-detail-item">
                    <strong>Location:</strong> {escape(f"{ip_geo.get('city', 'Unknown')}, {ip_geo.get('region', 'Unknown')}, {ip_geo.get('country', 'Unknown')}")}
                </div>
                <div class="ip-detail-item">
                    <strong>ISP:</strong> {escape(ip_geo.get('isp', 'Unknown'))}
                </div>
                <div class="ip-detail-item">
                    <strong>Organization:</strong> {escape(ip_geo.get('org', 'Unknown'))}
                </div>
                <div class="ip-detail-item">
                    <strong>Total Visits:</strong> {len(ip_events)}
                </div>
                <div class="ip-detail-item">
                    <strong>Cloud Provider:</strong> {escape(ip_events[-1].get('cloud_provider', 'None detected')) if ip_events else 'None detected'}
                </div>
            </div>
            {render_events_table(sorted(ip_events, key=lambda x: x.get('timestamp', ''), reverse=True))}
        </div>
        """

    html = f"""
    <!DOCTYPE html>
    <html lang="en">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1.0">
        <title>LLM Citation Tracker - Enhanced Analytics</title>
        <style>
            :root {{
                --primary: #0f172a;
                --secondary: #1e293b;
                --accent: #3b82f6;
                --accent-light: #60a5fa;
                --success: #10b981;
                --warning: #f59e0b;
                --danger: #ef4444;
                --text: #f1f5f9;
                --text-muted: #94a3b8;
                --border: #334155;
                --panel: #1e293b;
                --panel-hover: #2d3748;
            }}

            * {{ box-sizing: border-box; margin: 0; padding: 0; }}
            
            body {{
                font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
                background: linear-gradient(135deg, var(--primary) 0%, #020617 100%);
                color: var(--text);
                line-height: 1.6;
                min-height: 100vh;
            }}

            .container {{
                max-width: 1400px;
                margin: 0 auto;
                padding: 20px;
            }}

            header {{
                background: var(--panel);
                border-radius: 16px;
                padding: 24px;
                margin-bottom: 24px;
                border: 1px solid var(--border);
                box-shadow: 0 10px 30px rgba(0, 0, 0, 0.3);
            }}

            .header-content {{
                display: flex;
                justify-content: space-between;
                align-items: center;
                flex-wrap: wrap;
                gap: 20px;
            }}

            .title {{
                font-size: 2rem;
                font-weight: 800;
                background: linear-gradient(135deg, #3b82f6, #8b5cf6);
                -webkit-background-clip: text;
                -webkit-text-fill-color: transparent;
                background-clip: text;
            }}

            .subtitle {{
                color: var(--text-muted);
                margin-top: 8px;
            }}

            .controls {{
                display: flex;
                gap: 12px;
                align-items: center;
            }}

            .input-group {{
                display: flex;
                gap: 8px;
                align-items: center;
            }}

            input, select, button {{
                background: var(--secondary);
                border: 1px solid var(--border);
                color: var(--text);
                padding: 10px 16px;
                border-radius: 8px;
                font-size: 14px;
            }}

            input:focus, select:focus {{
                outline: none;
                border-color: var(--accent);
                box-shadow: 0 0 0 3px rgba(59, 130, 246, 0.1);
            }}

            button {{
                background: var(--accent);
                cursor: pointer;
                font-weight: 600;
                transition: all 0.2s;
            }}

            button:hover {{
                background: var(--accent-light);
                transform: translateY(-1px);
            }}

            .stats-grid {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
                gap: 16px;
                margin-bottom: 24px;
            }}

            .stat-card {{
                background: var(--panel);
                border-radius: 12px;
                padding: 20px;
                border: 1px solid var(--border);
                display: flex;
                align-items: center;
                gap: 16px;
                transition: all 0.2s;
            }}

            .stat-card:hover {{
                background: var(--panel-hover);
                transform: translateY(-2px);
                box-shadow: 0 8px 25px rgba(0, 0, 0, 0.2);
            }}

            .stat-icon {{
                font-size: 2rem;
            }}

            .stat-value {{
                font-size: 1.5rem;
                font-weight: 700;
                color: var(--accent-light);
            }}

            .stat-title {{
                font-weight: 600;
                margin-bottom: 4px;
            }}

            .stat-subtitle {{
                color: var(--text-muted);
                font-size: 0.875rem;
            }}

            .panels-grid {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));
                gap: 20px;
                margin-bottom: 24px;
            }}

            .panel {{
                background: var(--panel);
                border-radius: 12px;
                padding: 24px;
                border: 1px solid var(--border);
                box-shadow: 0 4px 15px rgba(0, 0, 0, 0.1);
            }}

            .panel h3 {{
                margin-bottom: 20px;
                font-size: 1.25rem;
                display: flex;
                align-items: center;
                gap: 8px;
            }}

            .chart {{
                margin-top: 16px;
            }}

            .chart-title {{
                font-weight: 600;
                margin-bottom: 12px;
                color: var(--text-muted);
            }}

            .chart-items {{
                display: flex;
                flex-direction: column;
                gap: 8px;
            }}

            .chart-item {{
                display: flex;
                align-items: center;
                gap: 12px;
            }}

            .chart-label {{
                flex: 0 0 150px;
                font-size: 0.875rem;
                overflow: hidden;
                text-overflow: ellipsis;
                white-space: nowrap;
            }}

            .chart-bar-container {{
                flex: 1;
                display: flex;
                align-items: center;
                gap: 8px;
                position: relative;
            }}

            .chart-bar {{
                height: 8px;
                background: linear-gradient(90deg, var(--accent), var(--accent-light));
                border-radius: 4px;
                min-width: 4px;
                transition: all 0.3s ease;
            }}

            .chart-value {{
                font-size: 0.875rem;
                font-weight: 600;
                color: var(--text-muted);
                min-width: 30px;
            }}

            .table-container {{
                overflow-x: auto;
                margin-top: 16px;
            }}

            .events-table {{
                width: 100%;
                border-collapse: collapse;
                font-size: 0.875rem;
            }}

            .events-table th,
            .events-table td {{
                padding: 12px;
                text-align: left;
                border-bottom: 1px solid var(--border);
            }}

            .events-table th {{
                background: var(--secondary);
                font-weight: 600;
                color: var(--text-muted);
                position: sticky;
                top: 0;
            }}

            .events-table tr:hover {{
                background: rgba(59, 130, 246, 0.05);
            }}

            .bot-badge {{
                background: var(--accent);
                color: white;
                padding: 4px 8px;
                border-radius: 6px;
                font-size: 0.75rem;
                font-weight: 600;
            }}

            .cloud-badge {{
                background: var(--success);
                color: white;
                padding: 2px 6px;
                border-radius: 4px;
                font-size: 0.7rem;
                display: inline-block;
                margin-top: 4px;
            }}

            .url-link {{
                color: var(--accent-light);
                text-decoration: none;
            }}

            .url-link:hover {{
                text-decoration: underline;
            }}

            .text-muted {{
                color: var(--text-muted);
            }}

            .text-small {{
                font-size: 0.75rem;
            }}

            .empty {{
                color: var(--text-muted);
                text-align: center;
                padding: 40px 20px;
                font-style: italic;
            }}

            .ip-details {{
                display: grid;
                grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
                gap: 12px;
                margin-bottom: 20px;
                padding: 16px;
                background: var(--secondary);
                border-radius: 8px;
            }}

            .ip-detail-item {{
                font-size: 0.875rem;
            }}

            .full-width {{
                grid-column: 1 / -1;
            }}

            @media (max-width: 768px) {{
                .header-content {{
                    flex-direction: column;
                    align-items: stretch;
                }}
                
                .panels-grid {{
                    grid-template-columns: 1fr;
                }}
                
                .stats-grid {{
                    grid-template-columns: repeat(2, 1fr);
                }}
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <header>
                <div class="header-content">
                    <div>
                        <h1 class="title">🤖 LLM Citation Tracker</h1>
                        <p class="subtitle">Advanced AI bot detection and analytics for content monitoring</p>
                    </div>
                    <div class="controls">
                        <form method="get" class="input-group">
                            <input type="text" name="ip" value="{escape(ip or '')}" placeholder="Filter by IP address">
                            <select name="days">
                                <option value="1" {'selected' if days == 1 else ''}>Last 24h</option>
                                <option value="7" {'selected' if days == 7 else ''}>Last 7 days</option>
                                <option value="14" {'selected' if days == 14 else ''}>Last 14 days</option>
                                <option value="30" {'selected' if days == 30 else ''}>Last 30 days</option>
                            </select>
                            <button type="submit">Filter</button>
                        </form>
                    </div>
                </div>
            </header>

            <div class="stats-grid">
                {render_stat_card("Total Events", analysis["total_events"], f"Last {days} days: {analysis['recent_count']}", "📈")}
                {render_stat_card("Unique IPs", analysis["unique_ips"], f"Active bots: {analysis['unique_bots']}", "🌐")}
                {render_stat_card("Top Country", analysis["countries"][0][0] if analysis["countries"] else "N/A", f"{analysis['countries'][0][1]} visits" if analysis["countries"] else "", "🌍")}
                {render_stat_card("Cloud Traffic", len(analysis["cloud_providers"]), f"{sum(count for _, count in analysis['cloud_providers'])} requests", "☁️")}
            </div>

            <div class="panels-grid">
                <div class="panel">
                    <h3>🤖 Top AI Bots</h3>
                    {render_chart_data(analysis["top_bots"], "Bot Activity")}
                </div>
                
                <div class="panel">
                    <h3>🌍 Geographic Distribution</h3>
                    {render_chart_data(analysis["countries"], "By Country")}
                </div>
                
                <div class="panel">
                    <h3>☁️ Cloud Providers</h3>
                    {render_chart_data(analysis["cloud_providers"], "Detected Providers")}
                </div>
                
                <div class="panel">
                    <h3>🏙️ Top Cities</h3>
                    {render_chart_data(analysis["cities"], "By City")}
                </div>
            </div>

            {ip_analysis}

            <div class="panel full-width">
                <h3>📋 Recent Bot Activity</h3>
                {render_events_table(recent_events)}
            </div>
        </div>
    </body>
    </html>
    """
    
    return HTMLResponse(content=html)

@app.get("/api/stats")
async def get_stats(days: int = Query(7, ge=1, le=30)):
    """API endpoint for getting analytics data."""
    events = get_all_events()
    analysis = analyze_events(events, days)
    return JSONResponse(analysis)

@app.get("/api/events")
async def get_events(
    ip: Optional[str] = Query(None),
    bot: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=1000)
):
    """API endpoint for getting filtered events."""
    events = get_all_events()
    
    if ip:
        events = [e for e in events if e.get("ip") == ip]
    
    if bot:
        events = [e for e in events if bot.lower() in e.get("bot_name", "").lower()]
    
    # Sort by timestamp (newest first) and limit
    events = sorted(events, key=lambda x: x.get("timestamp", ""), reverse=True)[:limit]
    
    return JSONResponse({"events": events, "total": len(events)})

@app.get("/api/ip/{ip}")
async def get_ip_info(ip: str):
    """API endpoint for detailed IP information."""
    events = get_all_events()
    ip_events = [e for e in events if e.get("ip") == ip]
    
    if not ip_events:
        return JSONResponse({"error": "IP not found"}, status_code=404)
    
    # Get latest geo info
    latest_event = max(ip_events, key=lambda x: x.get("timestamp", ""))
    geo_info = latest_event.get("geo", {})
    
    # Analyze patterns for this IP
    bot_counts = Counter(e.get("bot_name") for e in ip_events)
    url_counts = Counter(e.get("url") for e in ip_events)
    
    # Time pattern analysis
    hourly_pattern = defaultdict(int)
    for event in ip_events:
        try:
            dt = datetime.fromisoformat(event.get("timestamp", "").replace("Z", ""))
            hourly_pattern[dt.hour] += 1
        except ValueError:
            continue
    
    return JSONResponse({
        "ip": ip,
        "total_visits": len(ip_events),
        "first_seen": min(e.get("timestamp") for e in ip_events),
        "last_seen": max(e.get("timestamp") for e in ip_events),
        "geo_info": geo_info,
        "cloud_provider": latest_event.get("cloud_provider"),
        "bot_types": dict(bot_counts),
        "top_urls": dict(url_counts.most_common(10)),
        "hourly_pattern": dict(hourly_pattern),
        "recent_events": ip_events[-10:]  # Last 10 events
    })

@app.get("/export")
async def export_data(
    format: str = Query("json", regex="^(json|csv)$"),
    days: int = Query(30, ge=1, le=365)
):
    """Export data in JSON or CSV format."""
    events = get_all_events()
    
    # Filter by date range
    cutoff_date = datetime.utcnow() - timedelta(days=days)
    filtered_events = [
        e for e in events 
        if datetime.fromisoformat(e.get("timestamp", "").replace("Z", "")) > cutoff_date
    ]
    
    if format == "json":
        return JSONResponse({
            "export_date": datetime.utcnow().isoformat(),
            "date_range_days": days,
            "total_events": len(filtered_events),
            "events": filtered_events
        })
    
    elif format == "csv":
        import csv
        import io
        
        output = io.StringIO()
        writer = csv.writer(output)
        
        # CSV headers
        writer.writerow([
            "timestamp", "bot_name", "ip", "country", "region", "city", 
            "cloud_provider", "url", "method", "user_agent"
        ])
        
        # CSV data
        for event in filtered_events:
            geo = event.get("geo", {})
            writer.writerow([
                event.get("timestamp", ""),
                event.get("bot_name", ""),
                event.get("ip", ""),
                geo.get("country", ""),
                geo.get("region", ""),
                geo.get("city", ""),
                event.get("cloud_provider", ""),
                event.get("url", ""),
                event.get("method", ""),
                event.get("user_agent", "")
            ])
        
        from fastapi.responses import StreamingResponse
        
        output.seek(0)
        return StreamingResponse(
            io.StringIO(output.getvalue()), 
            media_type="text/csv",
            headers={"Content-Disposition": f"attachment; filename=llm_bot_data_{days}days.csv"}
        )

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    events_count = len(get_all_events())
    return JSONResponse({
        "status": "healthy",
        "total_events": events_count,
        "timestamp": datetime.utcnow().isoformat()
    })

# Additional utility endpoints for advanced features

@app.get("/api/alerts")
async def get_alerts():
    """Get potential security alerts based on bot behavior."""
    events = get_all_events()
    recent_events = [
        e for e in events 
        if datetime.fromisoformat(e.get("timestamp", "").replace("Z", "")) > datetime.utcnow() - timedelta(hours=24)
    ]
    
    alerts = []
    
    # Alert 1: High frequency from single IP
    ip_counts = Counter(e.get("ip") for e in recent_events)
    for ip, count in ip_counts.items():
        if count > 50:  # More than 50 requests in 24h from one IP
            alerts.append({
                "type": "high_frequency",
                "severity": "warning" if count < 100 else "high",
                "message": f"High request frequency from IP {ip}: {count} requests in 24h",
                "ip": ip,
                "count": count
            })
    
    # Alert 2: New bot types detected
    all_time_bots = {e.get("bot_name") for e in events}
    recent_bots = {e.get("bot_name") for e in recent_events}
    new_bots = recent_bots - all_time_bots
    
    for bot in new_bots:
        if bot:
            alerts.append({
                "type": "new_bot",
                "severity": "info",
                "message": f"New bot type detected: {bot}",
                "bot_name": bot
            })
    
    # Alert 3: Unusual geographic patterns
    countries = Counter(e.get("geo", {}).get("country") for e in recent_events)
    if len(countries) > 20:  # Requests from more than 20 countries in 24h
        alerts.append({
            "type": "geographic_spread",
            "severity": "info", 
            "message": f"Wide geographic distribution: {len(countries)} countries in 24h",
            "country_count": len(countries)
        })
    
    return JSONResponse({
        "alerts": alerts,
        "alert_count": len(alerts),
        "generated_at": datetime.utcnow().isoformat()
    })

@app.get("/robots.txt")
async def robots_txt():
    """Serve robots.txt to control crawler behavior."""
    robots_content = """User-agent: GPTBot
Disallow: /

User-agent: CCBot  
Disallow: /

User-agent: ClaudeBot
Disallow: /

User-agent: Claude-Web
Disallow: /

User-agent: Google-Extended
Disallow: /

User-agent: PerplexityBot
Disallow: /

User-agent: *
Allow: /
"""
    from fastapi.responses import PlainTextResponse
    return PlainTextResponse(robots_content, media_type="text/plain")

if __name__ == "__main__":
    import uvicorn
    print("🚀 Starting Enhanced LLM Citation Tracker...")
    print("📊 Dashboard: http://localhost:8000")
    print("🔌 API Stats: http://localhost:8000/api/stats") 
    print("📥 Export Data: http://localhost:8000/export?format=json&days=7")
    print("🚨 Alerts: http://localhost:8000/api/alerts")
    uvicorn.run(app, host="0.0.0.0", port=8000)