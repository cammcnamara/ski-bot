"""
Tests for Ski Bot's pure logic: no network calls, so they run fast and
work offline.

Run:  pytest
"""

from datetime import date

from ski_bot import score_day, upcoming_weekend


# --- Dates -------------------------------------------------------------------

def test_weekday_points_to_coming_weekend():
    # Wednesday 2026-12-09 → Sat 12th, Sun 13th
    assert upcoming_weekend(date(2026, 12, 9)) == {
        "saturday": date(2026, 12, 12),
        "sunday": date(2026, 12, 13),
    }


def test_saturday_is_this_weekend():
    assert upcoming_weekend(date(2026, 12, 12))["saturday"] == date(2026, 12, 12)


def test_sunday_still_counts_as_this_weekend():
    assert upcoming_weekend(date(2026, 12, 13))["sunday"] == date(2026, 12, 13)


# --- Scoring -----------------------------------------------------------------

def test_closed_road_is_unreachable_not_ranked():
    result = score_day({"snow_in": 12}, {"status": "closed"}, "saturday")
    assert result["status"] == "unreachable"
    assert result["score"] is None


def test_missing_weather_is_unknown():
    result = score_day(None, {"status": "open"}, "saturday")
    assert result["status"] == "unknown"
    assert result["score"] is None
