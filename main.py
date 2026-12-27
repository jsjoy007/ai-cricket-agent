import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

REPORT_FILE = "cricket_report.json"
CRICKET_API_BASE = "https://api.cricapi.com/v1/currentMatches"
GEMINI_MODEL = "gemini-3.8-flash"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent"


def fetch_matches():
    api_key = os.getenv("CRICKET_API_KEY", "").strip()
    if not api_key:
        return [], False, "CRICKET_API_KEY secret is missing."
    query = urllib.parse.urlencode({"apikey": api_key, "offset": 0})
    request = urllib.request.Request(
        f"{CRICKET_API_BASE}?{query}",
        headers={"User-Agent": "AI-Cricket-Analyst/1.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=25) as response:
            payload = json.loads(response.read().decode("utf-8"))
        if payload.get("status") != "success":
            return [], True, str(payload.get("message") or "Cricket API returned an unsuccessful status.")
        return payload.get("data") or [], True, None
    except Exception as exc:
        return [], True, f"Cricket API request failed: {type(exc).__name__}: {exc}"


def safe_no_bet(match, reason):
    return {
        "match": match.get("name") or "Unknown match",
        "teams": match.get("teams") or [],
        "status": match.get("status") or "Unknown",
        "venue": match.get("venue") or "Not supplied",
        "decision": "NO BET",
        "confidence": 0,
        "data_quality": "LOW",
        "analysis": "AI analysis was not available.",
        "reason": reason
    }


def gemini_analyze(match):
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return safe_no_bet(match, "GEMINI_API_KEY secret পাওয়া যায়নি; AI analysis করা হয়নি।")

    # Only send the match fields actually supplied by CricAPI.
    match_data = {
        "name": match.get("name"),
        "teams": match.get("teams"),
        "status": match.get("status"),
        "venue": match.get("venue"),
        "date": match.get("date"),
        "matchType": match.get("matchType"),
        "score": match.get("score"),
        "series_id": match.get("series_id")
    }
    prompt = (
        "You are a cautious cricket data analyst. Analyze ONLY the supplied match data. "
        "Do not invent player statistics, form, injuries, pitch, weather, toss, odds, or live events. "
        "The feed may be incomplete. If evidence is insufficient, decision MUST be NO BET, "
        "confidence must be 0, and data_quality must be LOW. Do not claim guaranteed outcomes. "
        "Only recommend a market if the required relevant evidence is explicitly present in the input. "
        "Return one valid JSON object with keys: decision (NO BET or WATCH ONLY), confidence "
        "(integer 0-100; use 0 when evidence is insufficient), data_quality (LOW/MEDIUM/HIGH), "
        "analysis (short string), reason (short string), missing_data (array of strings), "
        "markets (array; empty when no supported market). Never return BET.\n\n"
        "MATCH DATA:\n" + json.dumps(match_data, ensure_ascii=False)
    )
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.1,
            "maxOutputTokens": 700,
            "responseMimeType": "application/json"
        }
    }
    request = urllib.request.Request(
        GEMINI_URL,
        data=json.dumps(body).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "x-goog-api-key": api_key
        },
        method="POST"
    )
    try:
        with urllib.request.urlopen(request, timeout=50) as response:
            result = json.loads(response.read().decode("utf-8"))
        text = result["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
        decision = parsed.get("decision", "NO BET")
        if decision not in ("NO BET", "WATCH ONLY"):
            decision = "NO BET"
        confidence = parsed.get("confidence", 0)
        if not isinstance(confidence, int) or not 0 <= confidence <= 100:
            confidence = 0
        quality = parsed.get("data_quality", "LOW")
        if quality not in ("LOW", "MEDIUM", "HIGH"):
            quality = "LOW"
        # With only current-match feed fields, do not allow unsupported betting advice.
        if not match_data.get("score") or not match_data.get("teams"):
            decision, confidence, quality = "NO BET", 0, "LOW"
        return {
            "match": match_data.get("name") or "Unknown match",
            "teams": match_data.get("teams") or [],
            "status": match_data.get("status") or "Unknown",
            "venue": match_data.get("venue") or "Not supplied",
            "decision": decision,
            "confidence": confidence,
            "data_quality": quality,
            "analysis": str(parsed.get("analysis") or "No sufficient analysis."),
            "reason": str(parsed.get("reason") or "Data is incomplete."),
            "missing_data": parsed.get("missing_data") if isinstance(parsed.get("missing_data"), list) else [],
            "markets": parsed.get("markets") if isinstance(parsed.get("markets"), list) else []
        }
    except Exception as exc:
        return safe_no_bet(
            match,
            f"Gemini analysis failed ({type(exc).__name__}). Safe fallback: NO BET."
        )


def main():
    print("AI CRICKET AGENT STARTED")
    matches, api_configured, error = fetch_matches()
    selected = [match for match in matches if isinstance(match, dict)][:3]
    reports = [gemini_analyze(match) for match in selected]
    gemini_configured = bool(os.getenv("GEMINI_API_KEY", "").strip())
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "api_configured": api_configured,
        "gemini_configured": gemini_configured,
        "matches_found": len(matches),
        "matches_analyzed": len(reports),
        "reports": reports,
        "sources": ["CricAPI currentMatches", f"Google Gemini {GEMINI_MODEL}"],
        "limitations": [
            "Bookmaker odds comparison is not connected",
            "Verified player-market statistics are not connected",
            "Pitch/weather/toss feeds are not connected",
            "Ball-by-ball live analysis is not connected"
        ],
        "error": error,
        "warning": "AI output is not a verified probability. No prediction or betting outcome is guaranteed. Incomplete data means NO BET."
    }
    with open(REPORT_FILE, "w", encoding="utf-8") as file:
        json.dump(report, file, indent=2, ensure_ascii=False)
    print(json.dumps(report, indent=2, ensure_ascii=False))
    print(f"Saved {REPORT_FILE}")


if __name__ == "__main__":
    main()
