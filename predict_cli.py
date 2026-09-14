"""
Terminal version, for when you just want the numbers without opening a browser.

Usage:
  python predict_cli.py               # current week
  python predict_cli.py --week 3
  python predict_cli.py --week 3 --year 2026
"""

import argparse
import predictor


def main():
    parser = argparse.ArgumentParser(description="Print NFL win predictions for a week.")
    parser.add_argument("--week", type=int, default=None)
    parser.add_argument("--year", type=int, default=None)
    args = parser.parse_args()

    data = predictor.predict_week(week=args.week, year=args.year)
    print(f"\nWeek {data['week']} predictions\n" + "-" * 40)

    for g in data["games"]:
        fav_name = g["home_name"] if g["predicted_winner"] == "home" else g["away_name"]
        print(f"{g['away_name']} ({g['away_record']})  @  {g['home_name']} ({g['home_record']})")
        print(f"  -> Pick: {fav_name}  ({g['confidence_pct']}% confidence)")
        print(f"     home {g['home_win_prob']}%  /  away {g['away_win_prob']}%")
        if g.get("completed"):
            status = "correct" if g.get("correct") else "missed"
            print(f"     [Final {g['actual_away_score']}-{g['actual_home_score']} -- call {status}]")
        print()


if __name__ == "__main__":
    main()
