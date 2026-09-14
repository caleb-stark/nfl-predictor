import json
import math
from pathlib import Path
import espn_client

MODEL_VERSION = "2.0"
WEIGHTS = {
    "season": 0.26,
    "margin": 0.20,
    "offense": 0.09,
    "defense": 0.09,
    "sos": 0.12,
    "recent": 0.19,
    "h2h": 0.05,
}
RECENT_GAMES_WINDOW = 6
H2H_GAMES_WINDOW = 8
HOME_FIELD_BONUS = 0.018
MIN_SEASON_GAMES = 6
HIST_PRIOR_SEASONS = 2
SCHEDULE_LOOKBACK_SEASONS = 4
BACKTEST_CACHE_DIR = Path(__file__).resolve().parent / "data_cache" / "backtests"


def _sigmoid(value):
    return 1 / (1 + math.exp(-value))


def historical_strength(team_id, prior_standings_by_year):
    values = []
    for index, item in enumerate(prior_standings_by_year):
        standings = item[1]
        team = standings.get(str(team_id))
        if team is None:
            continue
        weight = len(prior_standings_by_year) - index
        values.append((weight, team["win_pct"]))
    if not values:
        return None
    total_weight = sum(item[0] for item in values)
    return sum(item[0] * item[1] for item in values) / total_weight


def blended_season_pct(team_id, current_standings, hist_strength):
    current = current_standings.get(str(team_id))
    if current is None:
        if hist_strength is None:
            return 0.5
        return hist_strength
    games_played = current["wins"] + current["losses"] + current["ties"]
    if hist_strength is None:
        return current["win_pct"]
    current_weight = min(1.0, games_played / MIN_SEASON_GAMES)
    return current_weight * current["win_pct"] + (1 - current_weight) * hist_strength


def _weighted_average(values):
    if not values:
        return 0.5
    total_weight = 0.0
    total = 0.0
    for index, value in enumerate(values):
        weight = index + 1
        total_weight += weight
        total += weight * value
    return total / total_weight


def _game_performance_score(game):
    if game.get("tied"):
        outcome = 0.5
    elif game.get("won"):
        outcome = 1.0
    else:
        outcome = 0.0
    margin = game.get("team_score", 0) - game.get("opp_score", 0)
    margin_score = _sigmoid(margin / 7.0)
    return 0.6 * outcome + 0.4 * margin_score


def _team_recent_score(schedule):
    last_games = schedule[-RECENT_GAMES_WINDOW:]
    scores = [_game_performance_score(game) for game in last_games]
    return _weighted_average(scores)


def _team_h2h_score(opponent_id, schedule):
    meetings = []
    for game in schedule:
        if game.get("opponent_id") == str(opponent_id):
            meetings.append(game)
    meetings = meetings[-H2H_GAMES_WINDOW:]
    if not meetings:
        return None, 0
    scores = []
    for game in meetings:
        if game.get("tied"):
            scores.append(0.5)
        elif game.get("won"):
            scores.append(1.0)
        else:
            scores.append(0.0)
    raw = _weighted_average(scores)
    reliability = min(1.0, len(meetings) / 5.0)
    shrunk = 0.5 + (raw - 0.5) * reliability
    return shrunk, len(meetings)


def _record_from_games(team_id, games):
    wins = 0
    losses = 0
    ties = 0
    for game in games:
        if str(game["home_id"]) == str(team_id):
            team_score = game["home_score"]
            opp_score = game["away_score"]
        elif str(game["away_id"]) == str(team_id):
            team_score = game["away_score"]
            opp_score = game["home_score"]
        else:
            continue
        if team_score > opp_score:
            wins += 1
        elif team_score < opp_score:
            losses += 1
        else:
            ties += 1
    total = wins + losses + ties
    win_pct = 0.5
    if total:
        win_pct = (wins + 0.5 * ties) / total
    record = f"{wins}-{losses}"
    if ties:
        record += f"-{ties}"
    return {"wins": wins, "losses": losses, "ties": ties, "win_pct": win_pct, "record": record}


def _team_raw_metrics(team_id, games):
    points_for = 0
    points_against = 0
    count = 0
    for game in games:
        if str(game["home_id"]) == str(team_id):
            points_for += game["home_score"]
            points_against += game["away_score"]
            count += 1
        elif str(game["away_id"]) == str(team_id):
            points_for += game["away_score"]
            points_against += game["home_score"]
            count += 1
    if count == 0:
        return None
    pfpg = points_for / count
    papg = points_against / count
    return {
        "games": count,
        "pfpg": pfpg,
        "papg": papg,
        "margin": pfpg - papg,
    }


def _league_points_average(games):
    if not games:
        return 22.0
    total_points = 0
    team_games = 0
    for game in games:
        total_points += game["home_score"] + game["away_score"]
        team_games += 2
    if team_games == 0:
        return 22.0
    return total_points / team_games


def _metric_scores(raw, league_avg):
    if raw is None:
        return {"margin": 0.5, "offense": 0.5, "defense": 0.5}
    margin_score = _sigmoid(raw["margin"] / 6.5)
    offense_score = _sigmoid((raw["pfpg"] - league_avg) / 5.5)
    defense_score = _sigmoid((league_avg - raw["papg"]) / 5.5)
    return {
        "margin": margin_score,
        "offense": offense_score,
        "defense": defense_score,
    }


def _historical_metric_scores(team_id, games_by_prior_year):
    rows = []
    years = list(games_by_prior_year.keys())[:HIST_PRIOR_SEASONS]
    for index, year in enumerate(years):
        games = games_by_prior_year[year]
        raw = _team_raw_metrics(team_id, games)
        league_avg = _league_points_average(games)
        scores = _metric_scores(raw, league_avg)
        weight = len(years) - index
        rows.append((weight, scores))
    if not rows:
        return {"margin": 0.5, "offense": 0.5, "defense": 0.5}
    total_weight = sum(row[0] for row in rows)
    output = {}
    for key in ("margin", "offense", "defense"):
        output[key] = sum(row[0] * row[1][key] for row in rows) / total_weight
    return output


def _blended_metric_scores(team_id, current_games, games_by_prior_year):
    historical = _historical_metric_scores(team_id, games_by_prior_year)
    raw_current = _team_raw_metrics(team_id, current_games)
    if raw_current is None:
        return historical
    league_avg = _league_points_average(current_games)
    current = _metric_scores(raw_current, league_avg)
    current_weight = min(1.0, raw_current["games"] / MIN_SEASON_GAMES)
    output = {}
    for key in ("margin", "offense", "defense"):
        output[key] = current_weight * current[key] + (1 - current_weight) * historical[key]
    return output


def _strength_of_schedule(team_id, current_logs, season_strengths):
    games = current_logs.get(str(team_id), [])
    if not games:
        return 0.5
    values = []
    for game in games:
        opponent_id = str(game.get("opponent_id"))
        values.append(season_strengths.get(opponent_id, 0.5))
    if not values:
        return 0.5
    return sum(values) / len(values)


def _standings_from_schedules(team_ids, schedules_by_team, team_names):
    standings = {}
    for team_id in team_ids:
        wins = 0
        losses = 0
        ties = 0
        for game in schedules_by_team.get(team_id, []):
            if game.get("tied"):
                ties += 1
            elif game.get("won"):
                wins += 1
            else:
                losses += 1
        total = wins + losses + ties
        win_pct = 0.5
        if total:
            win_pct = (wins + 0.5 * ties) / total
        standings[team_id] = {
            "wins": wins,
            "losses": losses,
            "ties": ties,
            "win_pct": win_pct,
            "team_name": team_names.get(team_id, team_id),
        }
    return standings


def _team_logs_from_league_games(team_ids, games):
    logs = {str(team_id): [] for team_id in team_ids}
    for game in games:
        home_id = str(game["home_id"])
        away_id = str(game["away_id"])
        tied = game["home_score"] == game["away_score"]
        if home_id in logs:
            logs[home_id].append({
                "opponent_id": away_id,
                "opponent_name": game["away_name"],
                "won": game["home_score"] > game["away_score"],
                "tied": tied,
                "week": game["week"],
                "team_score": game["home_score"],
                "opp_score": game["away_score"],
                "home": True,
                "season": game["season"],
            })
        if away_id in logs:
            logs[away_id].append({
                "opponent_id": home_id,
                "opponent_name": game["home_name"],
                "won": game["away_score"] > game["home_score"],
                "tied": tied,
                "week": game["week"],
                "team_score": game["away_score"],
                "opp_score": game["home_score"],
                "home": False,
                "season": game["season"],
            })
    for team_id in logs:
        logs[team_id].sort(key=lambda game: (game.get("season") or 0, game.get("week") or 0))
    return logs


def _power_score(features):
    total = 0.0
    for key, weight in WEIGHTS.items():
        total += weight * features.get(key, 0.5)
    return total


def predict_game(home_id, away_id, standings, home_schedule, away_schedule, season_pct_overrides, metric_overrides, sos_overrides):
    home_stats = standings.get(str(home_id))
    away_stats = standings.get(str(away_id))
    if home_stats is None:
        home_stats = {"win_pct": 0.5, "wins": 0, "losses": 0, "ties": 0, "team_name": "Home"}
    if away_stats is None:
        away_stats = {"win_pct": 0.5, "wins": 0, "losses": 0, "ties": 0, "team_name": "Away"}

    home_h2h, home_meetings = _team_h2h_score(away_id, home_schedule)
    away_h2h, away_meetings = _team_h2h_score(home_id, away_schedule)
    if home_h2h is None:
        home_h2h_value = 0.5
    else:
        home_h2h_value = home_h2h
    if away_h2h is None:
        away_h2h_value = 0.5
    else:
        away_h2h_value = away_h2h

    home_metrics = metric_overrides.get(str(home_id), {"margin": 0.5, "offense": 0.5, "defense": 0.5})
    away_metrics = metric_overrides.get(str(away_id), {"margin": 0.5, "offense": 0.5, "defense": 0.5})

    home_features = {
        "season": season_pct_overrides.get(str(home_id), home_stats["win_pct"]),
        "margin": home_metrics["margin"],
        "offense": home_metrics["offense"],
        "defense": home_metrics["defense"],
        "sos": sos_overrides.get(str(home_id), 0.5),
        "recent": _team_recent_score(home_schedule),
        "h2h": home_h2h_value,
    }
    away_features = {
        "season": season_pct_overrides.get(str(away_id), away_stats["win_pct"]),
        "margin": away_metrics["margin"],
        "offense": away_metrics["offense"],
        "defense": away_metrics["defense"],
        "sos": sos_overrides.get(str(away_id), 0.5),
        "recent": _team_recent_score(away_schedule),
        "h2h": away_h2h_value,
    }

    home_power = _power_score(home_features) + HOME_FIELD_BONUS
    away_power = _power_score(away_features)
    diff = home_power - away_power
    home_win_prob = _sigmoid(4.0 * diff)
    if home_win_prob >= 0.5:
        predicted_winner = "home"
        confidence = home_win_prob
    else:
        predicted_winner = "away"
        confidence = 1 - home_win_prob

    home_record = f"{home_stats['wins']}-{home_stats['losses']}"
    if home_stats["ties"]:
        home_record += f"-{home_stats['ties']}"
    away_record = f"{away_stats['wins']}-{away_stats['losses']}"
    if away_stats["ties"]:
        away_record += f"-{away_stats['ties']}"

    return {
        "home_id": str(home_id),
        "away_id": str(away_id),
        "home_name": home_stats["team_name"],
        "away_name": away_stats["team_name"],
        "home_record": home_record,
        "away_record": away_record,
        "home_win_prob": round(home_win_prob * 100, 1),
        "away_win_prob": round((1 - home_win_prob) * 100, 1),
        "predicted_winner": predicted_winner,
        "confidence_pct": round(confidence * 100, 1),
        "h2h_meetings_used": max(home_meetings, away_meetings),
        "breakdown": {
            "home": {key: round(value, 3) for key, value in home_features.items()},
            "away": {key: round(value, 3) for key, value in away_features.items()},
        },
    }


def predict_week(week=None, year=None):
    scoreboard = espn_client.get_scoreboard(week=week, year=year)
    events = scoreboard.get("events", [])
    resolved_year = year
    if resolved_year is None:
        resolved_year = scoreboard.get("season", {}).get("year")
    resolved_week = week
    if resolved_week is None:
        for event in events:
            event_week = event.get("week", {}).get("number")
            if event_week is not None:
                resolved_week = event_week
                break
    if resolved_year is None:
        raise ValueError("Could not determine the NFL season year")

    team_ids = set()
    team_names = {}
    for event in events:
        competitions = event.get("competitions", [])
        if not competitions:
            continue
        for competitor in competitions[0].get("competitors", []):
            team = competitor.get("team", {})
            team_id = team.get("id")
            if team_id is None:
                continue
            team_id = str(team_id)
            team_ids.add(team_id)
            name = team.get("displayName") or team.get("name") or team_id
            team_names[team_id] = name

    prior_years = [resolved_year - offset for offset in range(1, HIST_PRIOR_SEASONS + 1)]
    history_years = [resolved_year - offset for offset in range(1, SCHEDULE_LOOKBACK_SEASONS + 1)]
    pairs = []
    if resolved_week is not None and resolved_week > 1:
        pairs.extend((resolved_year, current_week) for current_week in range(1, resolved_week))
    for history_year in history_years:
        pairs.extend((history_year, history_week) for history_week in range(1, 19))
    espn_client.prefetch_scoreboard_weeks(pairs)

    current_games = []
    if resolved_week is not None and resolved_week > 1:
        current_games = espn_client.get_season_games(resolved_year, through_week=resolved_week - 1)

    games_by_prior_year = {}
    history_games = []
    for history_year in history_years:
        season_games = espn_client.get_season_games(history_year)
        games_by_prior_year[history_year] = season_games
        history_games.extend(season_games)

    current_logs = _team_logs_from_league_games(team_ids, current_games)
    historical_logs = _team_logs_from_league_games(team_ids, history_games + current_games)
    standings = _standings_from_schedules(team_ids, current_logs, team_names)

    prior_standings_by_year = []
    prior_records = {}
    for prior_year in prior_years:
        year_games = games_by_prior_year.get(prior_year, [])
        year_standings = {}
        for team_id in team_ids:
            record = _record_from_games(team_id, year_games)
            year_standings[team_id] = {
                "wins": record["wins"],
                "losses": record["losses"],
                "ties": record["ties"],
                "win_pct": record["win_pct"],
                "team_name": team_names.get(team_id, team_id),
            }
            if prior_year == resolved_year - 1:
                prior_records[team_id] = record["record"]
        prior_standings_by_year.append((prior_year, year_standings))

    season_overrides = {}
    metric_overrides = {}
    for team_id in team_ids:
        historical = historical_strength(team_id, prior_standings_by_year)
        season_overrides[team_id] = blended_season_pct(team_id, standings, historical)
        metric_overrides[team_id] = _blended_metric_scores(team_id, current_games, games_by_prior_year)

    sos_overrides = {}
    for team_id in team_ids:
        sos_overrides[team_id] = _strength_of_schedule(team_id, current_logs, season_overrides)

    predictions = []
    for event in events:
        competitions = event.get("competitions", [])
        if not competitions:
            continue
        comp = competitions[0]
        competitors = comp.get("competitors", [])
        if len(competitors) != 2:
            continue
        home = next((item for item in competitors if item.get("homeAway") == "home"), competitors[0])
        away = next((item for item in competitors if item.get("homeAway") == "away"), competitors[1])
        home_id = str(home.get("team", {}).get("id"))
        away_id = str(away.get("team", {}).get("id"))
        prediction = predict_game(
            home_id,
            away_id,
            standings,
            historical_logs.get(home_id, []),
            historical_logs.get(away_id, []),
            season_overrides,
            metric_overrides,
            sos_overrides,
        )
        prediction["home_name"] = team_names.get(home_id, prediction["home_name"])
        prediction["away_name"] = team_names.get(away_id, prediction["away_name"])
        prediction["home_previous_record"] = prior_records.get(home_id, "0-0")
        prediction["away_previous_record"] = prior_records.get(away_id, "0-0")
        prediction["previous_season"] = resolved_year - 1
        prediction["game_date"] = event.get("date")
        prediction["status"] = comp.get("status", {}).get("type", {}).get("shortDetail")
        prediction["completed"] = comp.get("status", {}).get("type", {}).get("completed", False)
        if prediction["completed"]:
            try:
                home_score = int(float(home.get("score", 0)))
                away_score = int(float(away.get("score", 0)))
                prediction["actual_home_score"] = home_score
                prediction["actual_away_score"] = away_score
                if home_score > away_score:
                    prediction["actual_winner"] = "home"
                elif away_score > home_score:
                    prediction["actual_winner"] = "away"
                else:
                    prediction["actual_winner"] = "tie"
                prediction["correct"] = prediction["actual_winner"] == prediction["predicted_winner"]
            except (TypeError, ValueError):
                pass
        predictions.append(prediction)
    return {"week": resolved_week, "year": resolved_year, "model_version": MODEL_VERSION, "games": predictions}


def _backtest_cache_path(year):
    safe_version = MODEL_VERSION.replace(".", "_")
    return BACKTEST_CACHE_DIR / f"{year}_model_{safe_version}.json"


def backtest_season(year):
    path = _backtest_cache_path(year)
    if path.exists():
        try:
            with path.open("r", encoding="utf-8") as handle:
                return json.load(handle)
        except (OSError, json.JSONDecodeError):
            pass

    correct = 0
    total = 0
    brier_total = 0.0
    confidence_total = 0.0
    weekly = []
    for week in range(1, 19):
        result = predict_week(week=week, year=year)
        week_correct = 0
        week_total = 0
        for game in result.get("games", []):
            if not game.get("completed"):
                continue
            actual = game.get("actual_winner")
            if actual not in ("home", "away"):
                continue
            week_total += 1
            total += 1
            if game.get("correct"):
                week_correct += 1
                correct += 1
            home_actual = 0.0
            if actual == "home":
                home_actual = 1.0
            home_probability = game.get("home_win_prob", 50.0) / 100.0
            brier_total += (home_probability - home_actual) ** 2
            confidence_total += game.get("confidence_pct", 50.0)
        if week_total:
            weekly.append({
                "week": week,
                "correct": week_correct,
                "games": week_total,
                "accuracy_pct": round(week_correct / week_total * 100, 1),
            })

    accuracy = 0.0
    brier = 0.0
    average_confidence = 0.0
    if total:
        accuracy = correct / total * 100
        brier = brier_total / total
        average_confidence = confidence_total / total
    output = {
        "year": year,
        "model_version": MODEL_VERSION,
        "correct": correct,
        "games": total,
        "accuracy_pct": round(accuracy, 1),
        "brier_score": round(brier, 3),
        "average_confidence_pct": round(average_confidence, 1),
        "weeks": weekly,
    }
    BACKTEST_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    with temp.open("w", encoding="utf-8") as handle:
        json.dump(output, handle, separators=(",", ":"))
    temp.replace(path)
    return output
