from flask import Flask, jsonify, render_template, request
import predictor

app = Flask(__name__)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/predictions")
def api_predictions():
    week = request.args.get("week", type=int)
    year = request.args.get("year", type=int)
    try:
        result = predictor.predict_week(week=week, year=year)
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


@app.route("/api/backtest")
def api_backtest():
    year = request.args.get("year", type=int)
    if year is None:
        return jsonify({"error": "Choose a completed season to backtest."}), 400
    try:
        result = predictor.backtest_season(year)
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 502


if __name__ == "__main__":
    app.run(debug=True, port=5000)
