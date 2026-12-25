

import json
import os
import urllib.request
from datetime import datetime, timezone

REPORT_FILE = "cricket_report.json"

def fetch_json(url, headers=None):
    try:
        req = urllib.request.Request(url, headers=headers or {})
        with urllib.request.urlopen(req, timeout=15) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as error:
        print("Data source error:", error)
        return None

def get_matches():
    api_key = os.getenv("CRICKET_API_KEY")

    if not api_key:
        print("CRICKET_API_KEY not configured.")
        return []

    url = (
        "https://api.cricapi.com/v1/currentMatches"
        f"?apikey={api_key}&offset=0"
    )

    data = fetch_json(url)

    if not data or data.get("status") != "success":
        return []

    return data.get("data", [])

def analyze_match(match):
    name = match.get("name", "Unknown match")
    teams = match.get("teams", [])
    status = match.get("status", "Unknown")
    venue = match.get("venue", "Unknown")

    return {
        "match": name,
        "teams": teams,
        "status": status,
        "venue": venue,
        "decision": "INSUFFICIENT DATA - NO BET",
        "confidence": 0,
        "data_quality": "LOW",
        "reason": (
            "Reliable team, player, pitch and odds data "
            "are required before making a prediction."
        )
    }

def main():
    print("AI CRICKET AGENT STARTED")

    matches = get_matches()
    reports = []

    for match in matches[:3]:
        reports.append(analyze_match(match))

    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "matches_found": len(matches),
        "matches_analyzed": len(reports),
        "reports": reports,
        "warning": "No guaranteed winnings. Never bet on incomplete data."
    }

    with open(REPORT_FILE, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)

    print(json.dumps(report, indent=2, ensure_ascii=False))
    print("Analysis report saved.")

if __name__ == "__main__":
    main()
