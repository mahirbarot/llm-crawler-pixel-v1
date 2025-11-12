import requests
import time

# Test different bot User-Agents
bot_agents = {
    "GPTBot": "Mozilla/5.0 (compatible; GPTBot/1.0; +https://openai.com/bot)",
    "ClaudeBot": "Mozilla/5.0 (compatible; ClaudeBot/1.0; +https://claude.ai)",
    "CCBot": "Mozilla/5.0 (compatible; CCBot/2.0; +http://commoncrawl.org/faq/)",
    "Regular": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
}

base_url = "http://localhost:8000/pixel.gif"

for bot_name, user_agent in bot_agents.items():
    headers = {"User-Agent": user_agent}
    params = {
        "client_id": f"test_client_{bot_name.lower()}",
        "page": f"https://example.com/{bot_name.lower()}_page"
    }
    
    response = requests.get(base_url, headers=headers, params=params)
    print(f"{bot_name}: Status {response.status_code}")
    time.sleep(1)  # Small delay between requests

# Check logged events
events = requests.get("http://localhost:8000/events.json").json()
print(f"\nTotal events logged: {len(events)}")
for event in events:
    print(f"- {event['bot_name']} from {event['client_id']}")