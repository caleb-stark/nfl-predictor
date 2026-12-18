# NFL Weekly Predictor

A Python and Flask application that estimates NFL regular-season game outcomes using a weighted probabilistic model. It combines historical and current-season performance, retrieves game data from ESPN, and evaluates predictions through chronological backtesting.

The project focuses on interpretable prediction logic, historical data processing, probability evaluation, and efficient API access.

**Tech stack:** Python, Flask, Requests, JavaScript, HTML, CSS

## Features

- Weekly matchup predictions with home and away win probabilities.
- Team-level breakdowns of the statistical factors behind each prediction.
- Season and week selection, with final scores and retrospective pick comparisons for completed games.
- Historical regular-season backtesting with accuracy, Brier score, average confidence, and weekly results.
- Concurrent historical data prefetching and local caching.
- Browser dashboard, JSON API, and command-line interface.

## Prediction Methodology

Each team receives a composite strength score based on seven weighted factors:

| Factor | Weight |
| --- | ---: |
| Season strength | 26% |
| Scoring margin | 20% |
| Recent form | 19% |
| Strength of schedule | 12% |
| Offense | 9% |
| Defense | 9% |
| Head-to-head history | 5% |

The model blends win percentages and scoring metrics from the previous two seasons with current-season results. Current-season data gradually replaces those historical inputs over the team's first six games.

Recent form emphasizes the last six games, while head-to-head history uses up to eight meetings and reduces the influence of small samples.

After combining the factors, the model adds a home-field adjustment and converts the difference in team strength into a probability using a sigmoid function:

```text
home_probability = sigmoid(4 * (home_strength + 0.018 - away_strength))
away_probability = 1 - home_probability
```

The weights and transformation are manually specified. This is a heuristic probabilistic model, not a trained machine-learning system, and its probabilities should not be assumed to be calibrated.

## Backtesting and Evaluation

The backtest replays a regular season one week at a time. For each target week, the predictor constructs current-season features using completed games from earlier weeks and historical seasons. Target-week outcomes are used afterward to evaluate the predictions.

The backtest reports:

- **Accuracy:** Proportion of evaluated games with the correct predicted winner.
- **Brier score:** Mean squared difference between the predicted home-win probability and the actual binary outcome. Lower is better.
- **Average confidence:** Mean probability assigned to the predicted winner.
- **Weekly accuracy:** A breakdown of correct picks by week.

Tied games are excluded from the aggregate evaluation. Historical predictions are reconstructed retrospectively rather than retrieved from a record of picks saved before kickoff.

The chronological feature cutoff is designed to limit future-data leakage. Automated leakage regression tests and comparisons against baseline models are planned improvements.

## Architecture

```mermaid
flowchart TD
    ESPN[ESPN NFL scoreboard API] --> Client[ESPN client]
    Client <--> Cache[Memory and disk caches]
    Client --> Model[Prediction engine]
    Model --> Backtest[Season backtest]
    Model --> Flask[Flask JSON API]
    Backtest --> Flask
    Flask --> UI[Web dashboard]
    Model --> CLI[Command-line interface]
```

### Data Retrieval and Caching

The ESPN client retrieves regular-season scoreboard data and normalizes completed games into team records and scoring metrics.

Historical scoreboard requests are prefetched concurrently using a thread pool with up to 12 workers.

- In-memory caching avoids repeated requests within the running process.
- Persistent ESPN responses are stored in `data_cache/espn/`, keyed by a hash of the request URL and parameters.
- Current-season requests use a 15-minute freshness window; historical-year responses are reused without expiration.
- Backtest summaries are stored in `data_cache/backtests/` with the season and model version in the filename.

## Getting Started

### Prerequisites

- Python 3
- pip
- Internet connection for uncached ESPN data

### Installation

```bash
git clone https://github.com/caleb-stark/nfl-predictor.git
cd nfl-predictor
python -m venv .venv
```

Activate the virtual environment:

**macOS / Linux**

```bash
source .venv/bin/activate
```

**Windows PowerShell**

```powershell
.\.venv\Scripts\Activate.ps1
```

Install dependencies and start the application:

```bash
python -m pip install -r requirements.txt
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000).

Select a season and week to view predictions, or use the Backtest panel to evaluate a completed regular season.

The first historical request may take longer while caches are populated.

### Command-Line Usage

```bash
python predict_cli.py
python predict_cli.py --week 3 --year 2025
```

### JSON API

| Endpoint | Query Parameters | Purpose |
| --- | --- | --- |
| `/api/predictions` | `week`, `year` (optional) | Weekly matchup predictions and feature breakdowns |
| `/api/backtest` | `year` (required) | Season evaluation summary |

Example requests:

```bash
curl "http://127.0.0.1:5000/api/predictions?week=3&year=2025"
curl "http://127.0.0.1:5000/api/backtest?year=2025"
```

## Project Structure

```text
nfl-predictor/
├── app.py             Flask routes and JSON API
├── predictor.py       Feature calculations, predictions and backtesting
├── espn_client.py     ESPN requests, parsing, caching and prefetching
├── predict_cli.py     Command-line interface
├── cap_data.py        Optional, unused salary-cap experiment
├── templates/        Dashboard HTML
├── static/           JavaScript and CSS
└── requirements.txt Python dependencies
```

## Known Limitations

- ESPN endpoints are unofficial and may change without notice.
- The model uses team-level historical statistics rather than player injuries, lineup changes, or other real-time context.
- Backtesting uses week-level cutoffs and assumes historical API responses are accurate.
- Historical predictions are not a timestamped archive of pregame inputs.
- The current implementation iterates over 18 regular-season weeks and does not validate season completeness before caching a backtest.

This project is intended for software engineering and sports analytics exploration.

## Author

[Caleb Stark](https://github.com/caleb-stark)
