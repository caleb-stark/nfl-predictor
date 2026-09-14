"""
Thin wrapper around ESPN's public (unofficial, free, no API key) NFL endpoints.

These endpoints are not officially documented by ESPN and can change shape
without notice. Every parser in this file is defensive (uses .get with
fallbacks) so a missing field degrades gracefully instead of crashing the
whole prediction run.

Base host: site.api.espn.com
"""

import requests
import json
import hashlib
import time
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

BASE = "https://site.api.espn.com/apis/site/v2/sports/football/nfl"

# A short-lived in-memory cache so one prediction run doesn't hit the same
# team schedule endpoint 10+ times (each game touches 2 teams, and h2h/recent
# form both need schedule data).
_cache = {}
_cache_times = {}
CACHE_DIR = Path(__file__).resolve().parent / "data_cache" / "espn"
CURRENT_CACHE_SECONDS = 900


def _cache_key(url, params):
    payload = json.dumps([url, sorted((params or {}).items())], separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _cache_path(url, params):
    return CACHE_DIR / f"{_cache_key(url, params)}.json"


def _read_disk_cache(url, params, max_age=None):
    path = _cache_path(url, params)
    if not path.exists():
        return None
    if max_age is not None and time.time() - path.stat().st_mtime > max_age:
        return None
    try:
        with path.open("r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return None


def _write_disk_cache(url, params, data):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    path = _cache_path(url, params)
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as f:
        json.dump(data, f, separators=(",", ":"))
    temp.replace(path)


def _get(url, params=None, persist=False, max_age=None):
    key = (url, tuple(sorted((params or {}).items())))
    if key in _cache:
        cached_at = _cache_times.get(key, 0)
        if max_age is None or time.time() - cached_at <= max_age:
            return _cache[key]
        _cache.pop(key, None)
        _cache_times.pop(key, None)
    if persist:
        data = _read_disk_cache(url, params, max_age=max_age)
        if data is not None:
            _cache[key] = data
            _cache_times[key] = time.time()
            return data
    resp = requests.get(url, params=params, timeout=15)
    resp.raise_for_status()
    data = resp.json()
    _cache[key] = data
    _cache_times[key] = time.time()
    if persist:
        _write_disk_cache(url, params, data)
    return data


def get_scoreboard(week=None, year=None, seasontype=2):
    """
    Returns the full scoreboard payload for a given week (has "events" and
    "season" keys, among others).
    seasontype: 1 = preseason, 2 = regular season, 3 = postseason
    If week/year are None, ESPN returns the current week automatically.
    """
    params = {"seasontype": seasontype}
    if week is not None:
        params["week"] = week
    if year is not None:
        params["dates"] = str(year)
    persist = year is not None
    max_age = None if year is not None and int(year) < datetime.now().year else CURRENT_CACHE_SECONDS
    return _get(f"{BASE}/scoreboard", params=params, persist=persist, max_age=max_age)


def get_standings(year=None):
    """
    Returns a flat dict: { team_id (str): {"wins": int, "losses": int, "ties": int,
    "win_pct": float, "team_name": str} }
    """
    params = {}
    if year is not None:
        params["season"] = year
    persist = year is not None
    max_age = None if year is not None and int(year) < datetime.now().year else CURRENT_CACHE_SECONDS
    data = _get(f"{BASE}/standings", params=params, persist=persist, max_age=max_age)

    result = {}
    groups = data.get("children", [])
    for group in groups:
        entries = group.get("standings", {}).get("entries", [])
        for entry in entries:
            team = entry.get("team", {})
            team_id = str(team.get("id"))
            stats = {s.get("name"): s.get("value") for s in entry.get("stats", [])}
            wins = stats.get("wins", 0) or 0
            losses = stats.get("losses", 0) or 0
            ties = stats.get("ties", 0) or 0
            games = wins + losses + ties
            win_pct = stats.get("winPercent")
            if win_pct is None:
                win_pct = (wins + 0.5 * ties) / games if games > 0 else 0.5
            result[team_id] = {
                "wins": int(wins),
                "losses": int(losses),
                "ties": int(ties),
                "win_pct": float(win_pct),
                "team_name": team.get("displayName", team_id),
            }
    return result


def get_team_schedule(team_id, year=None):
    """
    Returns a list of completed games for a team, oldest first, each as:
    {"opponent_id": str, "opponent_name": str, "won": bool, "week": int,
     "team_score": int, "opp_score": int, "home": bool, "season": int|None}
    Only includes games that have already been played.
    """
    params = {}
    if year is not None:
        params["season"] = year
    persist = year is not None
    max_age = None if year is not None and int(year) < datetime.now().year else CURRENT_CACHE_SECONDS
    data = _get(f"{BASE}/teams/{team_id}/schedule", params=params, persist=persist, max_age=max_age)

    games = []
    for event in data.get("events", []):
        season_type = event.get("season", {}).get("type")
        if season_type is not None and season_type != 2:
            continue
        competitions = event.get("competitions", [])
        if not competitions:
            continue
        comp = competitions[0]
        status = comp.get("status", {}).get("type", {})
        if not status.get("completed"):
            continue  # skip future/unplayed games

        competitors = comp.get("competitors", [])
        if len(competitors) != 2:
            continue

        me = next((c for c in competitors if str(c.get("team", {}).get("id")) == str(team_id)), None)
        opp = next((c for c in competitors if str(c.get("team", {}).get("id")) != str(team_id)), None)
        if me is None or opp is None:
            continue

        try:
            my_score = int(float(me.get("score", 0)))
            opp_score = int(float(opp.get("score", 0)))
        except (TypeError, ValueError):
            continue

        games.append({
            "opponent_id": str(opp.get("team", {}).get("id")),
            "opponent_name": opp.get("team", {}).get("displayName", "Unknown"),
            "won": my_score > opp_score,
            "tied": my_score == opp_score,
            "week": event.get("week", {}).get("number"),
            "team_score": my_score,
            "opp_score": opp_score,
            "home": me.get("homeAway") == "home",
            "season": year,
        })

    return games


def get_team_schedule_multi_season(team_id, years):
    """
    Fetches a team's completed games across several seasons and concatenates
    them in chronological order (oldest season first, and within a season,
    the order ESPN returns them in, which is chronological by week).

    years: any iterable of season years, in any order - this function sorts
    them ascending before concatenating so recency-weighting downstream
    (which assumes "later in the list = more recent") stays correct.
    """
    combined = []
    for yr in sorted(years):
        combined.extend(get_team_schedule(team_id, year=yr))
    return combined


def prefetch_team_schedules(team_ids, years):
    """
    Warms the cache for every (team_id, year) combination concurrently.
    Doing this serially would mean dozens of sequential HTTP round-trips
    per week once you're pulling in several seasons of history for every
    team in the slate - this cuts that down to roughly one round-trip's
    worth of wall-clock time.
    """
    pairs = [(tid, yr) for tid in team_ids for yr in years]
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {pool.submit(get_team_schedule, tid, yr): (tid, yr) for tid, yr in pairs}
        for future in as_completed(futures):
            try:
                future.result()
            except Exception:
                pass  # a single failed team/year shouldn't break the whole week


def get_week_games(year, week):
    data = get_scoreboard(week=week, year=year, seasontype=2)
    games = []
    for event in data.get("events", []):
        competitions = event.get("competitions", [])
        if not competitions:
            continue
        comp = competitions[0]
        status = comp.get("status", {}).get("type", {})
        if not status.get("completed"):
            continue
        competitors = comp.get("competitors", [])
        if len(competitors) != 2:
            continue
        home = next((c for c in competitors if c.get("homeAway") == "home"), None)
        away = next((c for c in competitors if c.get("homeAway") == "away"), None)
        if home is None or away is None:
            continue
        home_team = home.get("team", {})
        away_team = away.get("team", {})
        home_id = home_team.get("id")
        away_id = away_team.get("id")
        if home_id is None or away_id is None:
            continue
        try:
            home_score = int(float(home.get("score", 0)))
            away_score = int(float(away.get("score", 0)))
        except (TypeError, ValueError):
            continue
        games.append({
            "season": year,
            "week": week,
            "home_id": str(home_id),
            "away_id": str(away_id),
            "home_name": home_team.get("displayName", str(home_id)),
            "away_name": away_team.get("displayName", str(away_id)),
            "home_score": home_score,
            "away_score": away_score,
        })
    return games


def get_season_games(year, through_week=None):
    last_week = 18
    if through_week is not None:
        last_week = max(0, min(18, through_week))
    games = []
    for week in range(1, last_week + 1):
        games.extend(get_week_games(year, week))
    return games


def prefetch_scoreboard_weeks(year_week_pairs):
    pairs = list(year_week_pairs)
    with ThreadPoolExecutor(max_workers=12) as pool:
        futures = {
            pool.submit(get_scoreboard, week=week, year=year, seasontype=2): (year, week)
            for year, week in pairs
        }
        for future in as_completed(futures):
            try:
                future.result()
            except Exception:
                pass
