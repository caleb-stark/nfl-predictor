"""
Optional salary cap signal - OFF by default.

There's no free, reliable API for NFL salary cap space, so this module is a
manual lookup table you'd fill in yourself (e.g. from a site like
overthecap.com) if you decide you want to experiment with this factor.

Format: ESPN team id -> cap space in millions of dollars.
Find team ids by checking the "id" field in a standings/schedule response,
or from ESPN's team list.

Example (made up numbers - replace with real ones):
CAP_SPACE = {
    "22": 12.4,   # Arizona Cardinals
    "1":  3.1,    # Atlanta Falcons
    ...
}

To actually use this in predictions:
1. Fill in CAP_SPACE below with real numbers for the teams playing this week.
2. In predictor.py, set WEIGHTS["cap"] to something like 0.10 and reduce the
   other weights so they still sum to 1.0.
3. Decide the direction: your hypothesis was "more cap space = less proven,
   younger roster = less likely to win", so cap_score_for_team() below turns
   MORE space into a LOWER score. Flip the formula if your data suggests
   otherwise once you've tried it.
"""

CAP_SPACE = {
    # "team_id": cap_space_in_millions,
}


def cap_score_for_team(team_id, all_cap_space=None):
    """
    Turns raw cap space into a 0..1 score where LOWER cap space (i.e. a team
    that spent up to the cap on proven veterans) scores HIGHER, per your
    hypothesis. Returns 0.5 (neutral) if we have no data for this team.
    """
    space_map = all_cap_space if all_cap_space is not None else CAP_SPACE
    team_space = space_map.get(str(team_id))
    if team_space is None or not space_map:
        return 0.5

    values = list(space_map.values())
    lo, hi = min(values), max(values)
    if hi == lo:
        return 0.5

    # normalize 0..1 where 1 = least cap space (most "invested"/veteran)
    normalized_spend = 1 - ((team_space - lo) / (hi - lo))
    return normalized_spend


def build_cap_scores(team_ids, all_cap_space=None):
    return {str(tid): cap_score_for_team(tid, all_cap_space) for tid in team_ids}
