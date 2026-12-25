import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

REPORT_FILE = "cricket_report.json"
API_BASE = "https://api.cricapi.com/v1/currentMatches"

def fetch_matches():
    api_key = os.getenv("CRICKET_API_KEY", "").strip()
    if not api_key:
        return [], False, "CRICKET_API_KEY secret is missing."

    query = urllib.parse.urlencode({"apikey": api_key, "offset": 0})
    request = urllib.request.Request(
        f"{API_BASE}?{query}",
        headers={"User-Agent": "AI-Cricket-Analyst/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("status") != "success":
            return [], True, str(payload.get("原因") or payload.get("message") or "Cricket API returned an unsuccessful status.")
        return payload.get("data") or [], True, None
    except Exception as exc:
        return [], True, f"API request failed: {type(exc).__name__}: {exc}"

def make_report(match):
    teams = match.get("teams") or []
    return {
        "match": match.get("name") or "Unknown match",
        "teams": teams,
        "status": match.get("status") or "Unknown",
        "venue": match.get("venue") or "Not supplied",
        "decision": "NO BET",
        "confidence": 0,
        "data_quality": "LOW",
        "reason": (
            "এই ডেটা ফিডে যাচাইকৃত player form, pitch/weather/toss এবং bookmaker odds একসঙ্গে নেই। "
            "তাই নির্ভরযোগ্য সম্ভাবনা গণনা করা যাচ্ছে না; কোনো বাজির পরামর্শ নয়।"
        )
    }

def main():
    print("AI CRICKET AGENT STARTED")
    matches, api_configured, error = fetch_matches()
    reports = [make_report(match) for match in matches[:3] if isinstance(match, dict)]
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "api_configured": api_configured,
        "matches_found": len(matches),
        "matches_analyzed": len(reports),
        "reports": reports,
        "source": "CricAPI currentMatches",
        "limitations": [
            "No bookmaker odds comparison connected",
            "No verified player-market analysis connected",
            "No pitch/weather/toss analysis connected",
            "No ball-by-ball live analysis connected"
        ],
        "error": error,
        "warning": "No prediction or betting outcome is guaranteed. Incomplete data means NO BET."
    }
    with open(REPORT_FILE, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Saved {REPORT_FILE}")

if __name__ == "__main__":
    main()
