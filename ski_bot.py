"""
Ski Bot: decides whether and where to ski this weekend.

WHAT THIS SCRIPT DOES
    1. For each resort (Stevens, Crystal, Snoqualmie), gather:
         - weather forecast for Saturday and Sunday  (National Weather Service)
         - road / pass status                        (WSDOT Traveler API)
         - a highway camera snapshot URL             (WSDOT Traveler API)
    2. Score each resort separately for Saturday and Sunday.
    3. Write two files into site/ for the website to read:
         - site/data.json    → read by site/index.html to draw the resort cards
         - site/summary.txt  → fetched by an iPhone Shortcut on Thursday evening

HOW TO RUN
    source .venv/bin/activate
    export WSDOT_KEY=...          # only needed once WSDOT fetching is built
    python ski_bot.py

HOW THE FILE IS ORGANIZED (top to bottom)
    1. CONFIG      - resorts, scoring weights, API settings (the stuff you tune)
    2. DATES       - figuring out which Saturday/Sunday is "this weekend"
    3. FETCHERS    - one function per data source; each returns plain dicts
    4. SCORING     - turns weather + road data into a score per day
    5. OUTPUT      - builds data.json and summary.txt
    6. MAIN        - glues it all together

DESIGN RULES (from instructions.md)
    - Never hardcode keys. WSDOT_KEY comes from the environment only.
    - A data source that fails must never crash the run. It's recorded as
      missing so the website can flag it, and everything else still works.
    - Link to resort webcam pages; never scrape them.

BUILD STATUS
    Each unbuilt piece raises NotImplementedError with the step it belongs to.
    The script still runs end to end: unbuilt sources show up as "missing".
"""

import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import requests


# =============================================================================
# 1. CONFIG
# =============================================================================

# Where the website lives. The script writes its output files here.
SITE_DIR = Path(__file__).parent / "site"

# All "what day is it" logic uses Pacific time, not the server's clock
# (GitHub Actions runs in UTC).
PACIFIC = ZoneInfo("America/Los_Angeles")

# The NWS API requires a User-Agent that identifies the app and a contact.
# TODO: replace the contact with your email or GitHub repo URL.
NWS_USER_AGENT = "ski-bot (contact: YOUR_EMAIL_OR_REPO_URL)"

# Read the WSDOT key from the environment. It's None if not set, and the
# WSDOT fetchers report that as missing data instead of crashing.
WSDOT_KEY = os.environ.get("WSDOT_KEY")

# Network timeout (seconds) for every HTTP request, so a slow API can't hang
# the GitHub Actions run.
HTTP_TIMEOUT = 20

# Data older than this is flagged "stale" on the website.
STALE_AFTER_HOURS = 8

# The resorts. Everything resort-specific lives here so adding or changing a
# resort never means touching the logic below.
#   lat/lon        → base-area coordinates, used for the NWS forecast lookup
#   wsdot_pass     → name of the matching WSDOT mountain pass report
#   wsdot_highway  → highway whose alerts we check (Crystal has no pass report,
#                    so it relies on SR 410 alerts alone)
#   webcam_url     → resort's own webcam page (linked, never scraped)
RESORTS = [
    {
        "id": "stevens",
        "name": "Stevens Pass",
        "lat": 47.7448,
        "lon": -121.0890,
        "wsdot_pass": "Stevens Pass US 2",
        "wsdot_highway": "002",
        "webcam_url": "https://www.stevenspass.com/the-mountain/mountain-conditions/mountain-cams.aspx",
    },
    {
        "id": "crystal",
        "name": "Crystal Mountain",
        "lat": 46.9282,
        "lon": -121.5045,
        "wsdot_pass": None,
        "wsdot_highway": "410",
        "webcam_url": "https://www.crystalmountainresort.com/the-mountain/mountain-report-and-webcams",
    },
    {
        "id": "snoqualmie",
        "name": "Summit at Snoqualmie",
        "lat": 47.4245,
        "lon": -121.4137,
        "wsdot_pass": "Snoqualmie Pass I-90",
        "wsdot_highway": "090",
        "webcam_url": "https://www.summitatsnoqualmie.com/mountain-cams",
    },
]

# Scoring weights: a starting guess, meant to be tuned.
# A day's score = (snow points) minus (penalties). Higher is better.
SCORING = {
    "points_per_inch_of_snow": 10,   # reward: each forecast inch of new snow
    "wind_penalty_above_mph": 30,    # wind above this many mph starts to hurt...
    "points_per_mph_over": 2,        # ...losing this many points per extra mph
    "rain_penalty_above_f": 34,      # a high temp above this suggests rain...
    "rain_penalty": 25,              # ...and costs this many points
    "crowd_penalty": {               # flat penalty for weekend crowds
        "saturday": 10,
        "sunday": 5,
    },
}


# =============================================================================
# 2. DATES
# =============================================================================

def upcoming_weekend(today: date) -> dict[str, date]:
    """
    Return the dates of "this weekend" relative to `today`.

    Mon-Fri → the coming Saturday and Sunday.
    Saturday → today and tomorrow.
    Sunday → yesterday (already past) and today. Sunday is still useful, so
             we don't jump ahead to next weekend until Monday.
    """
    days_until_saturday = (5 - today.weekday()) % 7   # weekday(): Mon=0 ... Sun=6
    if today.weekday() == 6:                           # Sunday: go back one day
        days_until_saturday = -1
    saturday = today + timedelta(days=days_until_saturday)
    return {"saturday": saturday, "sunday": saturday + timedelta(days=1)}


# =============================================================================
# 3. FETCHERS
# Each fetcher takes one resort (plus the weekend dates if needed) and returns
# a plain dict. If something goes wrong it just raises; fetch_safely() in MAIN
# catches the error and records the source as missing.
# =============================================================================

def fetch_nws_forecast(resort: dict, weekend: dict[str, date]) -> dict:
    """
    STEP 1: Weather for Saturday and Sunday from the National Weather Service.

    Plan:
      1. GET https://api.weather.gov/points/{lat},{lon}
         → its "forecastGridData" URL is the raw hourly grid for that spot.
      2. GET that grid URL and read the snowfallAmount, temperature and
         windSpeed series.
      3. Add up / take the max of those values for each weekend day
         (in Pacific time).

    Returns:
      {
        "saturday": {"snow_in": 6.0, "temp_high_f": 28, "wind_max_mph": 15},
        "sunday":   {"snow_in": 2.0, "temp_high_f": 31, "wind_max_mph": 25},
      }
    """
    raise NotImplementedError("NWS forecast is built in Step 1")


def fetch_wsdot_road(resort: dict) -> dict:
    """
    STEP 2: Road status from WSDOT (pass report and/or highway alerts).

    Plan:
      - If the resort has a wsdot_pass, read that pass report
        (restrictions, whether it's closed).
      - Read highway alerts for wsdot_highway (this is all Crystal gets).
      - Squash it all into one status.

    Returns:
      {"status": "open" | "restricted" | "closed", "detail": "Traction tires advised"}
    """
    if not WSDOT_KEY:
        raise RuntimeError("WSDOT_KEY environment variable is not set")
    raise NotImplementedError("WSDOT road status is built in Step 2")


def fetch_wsdot_camera(resort: dict) -> dict:
    """
    STEP 2: A highway camera image near the resort, from WSDOT's camera API.

    (This is WSDOT's public camera feed, not the resort's webcams. Those
    are only linked, never scraped.)

    Returns:
      {"image_url": "https://images.wsdot.wa.gov/...jpg", "title": "US 2 at Stevens Pass"}
    """
    if not WSDOT_KEY:
        raise RuntimeError("WSDOT_KEY environment variable is not set")
    raise NotImplementedError("WSDOT cameras are built in Step 2")


# =============================================================================
# 4. SCORING
# =============================================================================

def score_day(weather: dict | None, road: dict | None, day_name: str) -> dict:
    """
    STEP 3: Score one resort for one day.

    Rules (weights live in SCORING above):
      + forecast snow
      - strong wind, above-freezing temps (rain), weekend crowds
      - closed road → status "unreachable" and no score (it isn't ranked)
      - no weather data → status "unknown" and no score

    Returns:
      {"score": 42 | None, "status": "ok" | "unreachable" | "unknown",
       "reasons": ["+60 for 6 in of snow", "-10 for Saturday crowds"]}
    """
    if road and road.get("status") == "closed":
        return {"score": None, "status": "unreachable", "reasons": ["Road closed"]}
    if weather is None:
        return {"score": None, "status": "unknown", "reasons": ["No forecast data"]}
    raise NotImplementedError("Scoring is built in Step 3")


# =============================================================================
# 5. OUTPUT
# =============================================================================

def build_summary(report: dict) -> str:
    """
    STEP 4: Plain-text summary for the iPhone Shortcut. Short enough to read
    and forward as a text message.

    For now it just lists each resort and its scores (or why there's none).
    Step 4 turns it into a real recommendation ("Go to Stevens on Saturday").
    """
    lines = [f"Ski Bot ({report['weekend']['saturday']} weekend)"]
    for resort in report["resorts"]:
        parts = []
        for day_name, day in resort["days"].items():
            value = day["score"] if day["score"] is not None else day["status"]
            parts.append(f"{day_name[:3].title()} {value}")
        lines.append(f"{resort['name']}: " + ", ".join(parts))
    return "\n".join(lines) + "\n"


def write_outputs(report: dict) -> None:
    """Write site/data.json and site/summary.txt."""
    SITE_DIR.mkdir(exist_ok=True)
    (SITE_DIR / "data.json").write_text(json.dumps(report, indent=2))
    (SITE_DIR / "summary.txt").write_text(build_summary(report))


# =============================================================================
# 6. MAIN
# =============================================================================

def fetch_safely(fetcher, *args) -> tuple[dict | None, dict]:
    """
    Call one fetcher and never let it crash the run.

    Returns (data, source_status):
      data          → whatever the fetcher returned, or None if it failed
      source_status → {"ok": bool, "fetched_at": ISO time, "error": str | None}
                      (written into data.json so the site can flag missing data)
    """
    fetched_at = datetime.now(timezone.utc).isoformat()
    try:
        return fetcher(*args), {"ok": True, "fetched_at": fetched_at, "error": None}
    except Exception as exc:  # deliberately broad: any failure = missing data
        return None, {"ok": False, "fetched_at": fetched_at, "error": str(exc)}


def build_resort(resort: dict, weekend: dict[str, date]) -> dict:
    """Gather everything for one resort and turn it into its card data."""
    weather, nws_status = fetch_safely(fetch_nws_forecast, resort, weekend)
    road, road_status = fetch_safely(fetch_wsdot_road, resort)
    camera, camera_status = fetch_safely(fetch_wsdot_camera, resort)

    days = {}
    for day_name, day_date in weekend.items():
        day_weather = weather.get(day_name) if weather else None
        day = {"date": day_date.isoformat(), "weather": day_weather}
        result, _ = fetch_safely(score_day, day_weather, road, day_name)
        day.update(result or {"score": None, "status": "unknown", "reasons": ["Scoring not built yet"]})
        days[day_name] = day

    return {
        "id": resort["id"],
        "name": resort["name"],
        "webcam_url": resort["webcam_url"],
        "road": road,
        "camera": camera,
        "days": days,
        "sources": {"nws": nws_status, "wsdot_road": road_status, "wsdot_camera": camera_status},
    }


def main() -> None:
    weekend = upcoming_weekend(datetime.now(PACIFIC).date())
    report = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "stale_after_hours": STALE_AFTER_HOURS,
        "weekend": {name: d.isoformat() for name, d in weekend.items()},
        "resorts": [build_resort(resort, weekend) for resort in RESORTS],
    }
    write_outputs(report)

    # Print a readable check in the terminal (Step 1: compare against resort reports)
    print(build_summary(report))
    for resort in report["resorts"]:
        for source, status in resort["sources"].items():
            if not status["ok"]:
                print(f"  [missing] {resort['name']} / {source}: {status['error']}")


if __name__ == "__main__":
    main()
