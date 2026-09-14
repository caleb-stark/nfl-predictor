# NFL Weekly Predictor

Run:

```bash
pip install -r requirements.txt
python app.py
```

Open `http://127.0.0.1:5000`.

The prediction model uses blended season strength, scoring margin, offense, defense, strength of schedule, recent form, head-to-head history, and home field. Previous-season inputs fade as the current season accumulates games.

The Backtest section replays a completed regular season one week at a time. Each prediction only receives games completed before that week, then the saved final result is used to score the pick. Results include pick accuracy and Brier score.

ESPN responses are stored under `data_cache/espn`. Historical responses remain on disk across restarts. Backtest summaries are stored under `data_cache/backtests` and are versioned with the prediction model.
