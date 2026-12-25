# AI Cricket Analyst

Android-friendly cricket dashboard with a scheduled report generator.

## What this version does
- Fetches current match data from CricAPI `currentMatches`.
- Produces a JSON report for up to three matches.
- Runs manually from GitHub Actions or daily at 08:00 Bangladesh time.
- Saves the report as a GitHub Actions artifact and commits `cricket_report.json` to the repository.
- Shows the report in `index.html`.

## Important limitations
This starter does **not** yet connect bookmaker odds, player markets, verified player form, pitch/weather/toss feeds, or ball-by-ball live analysis. It deliberately marks matches `NO BET` until those data sources and calculations are implemented. It cannot guarantee winnings or place bets.

## Setup
1. In the repository, open **Settings → Secrets and variables → Actions**.
2. Add a repository secret named `CRICKET_API_KEY` with your newly generated CricAPI key. Never paste the key into `index.html`, `main.py`, README, or chat.
3. Open **Actions → AI Cricket Agent Daily Analysis → Run workflow** to test.
4. When the run completes, check the run summary and the `cricket-analysis-report` artifact. A successful run should also add/update `cricket_report.json` in the repository.
5. Ensure GitHub Pages is enabled from `main` and `/ (root)`. Open the Pages URL to see the dashboard.

## Security
The repository source is public if the repository is public. The API key remains private only when stored in GitHub Actions Secrets. Do not commit secrets.
