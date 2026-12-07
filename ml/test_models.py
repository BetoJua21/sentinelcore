import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from models import InsufficientData, anomaly_windows, calendar_features, clean, train


ZONE = ZoneInfo("America/Mexico_City")


def event(timestamp, granted, uid="TEST"):
    return {"timestamp": timestamp, "rfidUid": uid, "granted": granted}


class ModelTests(unittest.TestCase):
    def test_calendar_uses_weekday_indicators_and_weeks(self):
        monday = datetime(2026, 11, 2).date()
        features = calendar_features([monday, monday + timedelta(days=1), monday + timedelta(days=7)], monday)
        self.assertEqual(features.shape, (3, 7))
        self.assertEqual(features["weekday_1"].tolist(), [0, 1, 0])
        self.assertEqual(features["weeks"].tolist(), [0, 1 / 7, 1])

    def test_forecast_evaluates_later_days_and_predicts_tomorrow_through_day_seven(self):
        today = datetime.now(ZONE).replace(hour=12, minute=0, second=0, microsecond=0)
        records = [event(day, index < 4 + day.weekday())
                   for offset in range(1, 31)
                   for day in [today - timedelta(days=offset)]
                   for index in range(10)]
        records += [event(today, True)] * 20
        result = train(records, ZONE.key, "forecast")
        self.assertEqual(set(result["metrics"]), {"MAE", "R²"})
        self.assertEqual(result["metrics"], {"MAE": 0.0, "R²": 1.0})
        self.assertEqual(result["evaluationDays"], 6)
        self.assertEqual(result["evaluation"][0]["date"], (today.date() - timedelta(days=6)).isoformat())
        self.assertEqual(result["predictions"], [
            {"date": day.isoformat(), "count": 4 + day.weekday()}
            for day in [today.date() + timedelta(days=offset) for offset in range(1, 8)]
        ])

    def test_windows_separate_cards_and_fifteen_minute_boundaries(self):
        start = datetime(2026, 11, 2, 9, tzinfo=ZONE)
        records = [event(start, True), event(start + timedelta(minutes=14), False),
                   event(start + timedelta(minutes=15), True), event(start, False, "OTHER")]
        windows = anomaly_windows(clean(records, ZONE))
        self.assertEqual(windows[["rfidUid", "attempts", "denied"]].values.tolist(),
                         [["OTHER", 1, 1], ["TEST", 2, 1], ["TEST", 1, 0]])

    def test_kmeans_keeps_three_clusters_and_raw_counts_for_display(self):
        start = datetime(2026, 11, 2, 9, tzinfo=ZONE)
        patterns = [(1, 0), (1, 1), (3, 2)] * 16 + [(12, 12)]
        records = [event(start + timedelta(minutes=15 * window, seconds=index), index >= denied)
                   for window, (attempts, denied) in enumerate(patterns) for index in range(attempts)]
        result = train(records, ZONE.key, "anomalies")
        self.assertEqual(result["clusters"], 3)
        self.assertEqual(set(result["metrics"]), {"Silhouette"})
        self.assertEqual(sum(point["count"] for point in result["points"]), len(patterns))
        self.assertTrue(any(point["attempts"] == point["denied"] == 12 and point["anomaly"]
                            for point in result["points"]))
        self.assertGreater(result["alerts"][0]["score"], 1)

    def test_models_reject_short_histories(self):
        for kind in ("forecast", "anomalies"):
            with self.subTest(kind=kind), self.assertRaises(InsufficientData):
                train([event(datetime.now(ZONE), True)], ZONE.key, kind)


if __name__ == "__main__":
    unittest.main()
