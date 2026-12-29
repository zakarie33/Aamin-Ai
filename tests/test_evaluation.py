"""The evaluation must be correct, reproducible and free of label leaks. No live calls."""
import json
import os
import re
import unittest
from collections import Counter
from unittest.mock import patch

from evaluation import evaluate as ev


def words(text):
    return set(re.findall(r"\w+", text.lower()))


class DatasetTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = {s: ev.load(s) for s in ev.SPLITS}
        cls.rows = [r for s in ev.SPLITS for r in cls.data[s]]

    def test_size_and_coverage(self):
        self.assertEqual({"dev": 60, "heldout": 90}, {s: len(r) for s, r in self.data.items()})
        for split in ev.SPLITS:
            found = {r["category"] for r in self.data[split]}
            self.assertLessEqual({"legitimate", "ambiguous", "fake_refund", "pin_theft", "phishing", "impersonation", "prize"}, found)
            self.assertEqual({"so", "en", "mixed"}, {r["language"] for r in self.data[split]})
            self.assertTrue(any(r["spelling_variant"] for r in self.data[split]))
        # Unseen scam patterns appear only in the held-out data.
        self.assertNotIn("novel", {r["category"] for r in self.data["dev"]})
        self.assertIn("novel", {r["category"] for r in self.data["heldout"]})

    def test_ids_and_messages_are_unique(self):
        self.assertEqual(150, len({r["id"] for r in self.rows}))
        self.assertEqual(150, len({r["text"].casefold() for r in self.rows}))

    def test_splits_share_no_near_duplicates(self):
        for a in self.data["dev"]:
            for b in self.data["heldout"]:
                x, y = words(a["text"]), words(b["text"])
                self.assertLess(len(x & y) / len(x | y), 0.6, (a["id"], b["id"]))

    def test_only_synthetic_identifiers(self):
        for r in self.rows:
            self.assertRegex(r["sender"], r"^DEMO-\d+$")
            self.assertNotRegex(r["text"], r"\d{7,}")
            for host in re.findall(r"(?:https?://|www\.)([^/\s]+)", r["text"]):
                self.assertTrue(host.endswith(".example") or host == "bit.ly", host)

    def test_context_does_not_reveal_the_label(self):
        row = self.data["heldout"][0]
        changed = {**row, "label": "fraud", "category": "prize", "id": "X", "language": "en", "spelling_variant": True}
        a, b = ev.context(row), ev.context(changed)
        for ctx in (a, b):
            for event in ctx["events"]:
                event.pop("timestamp")
        self.assertEqual(a, b)
        for r in self.rows:
            ctx = ev.context(r)
            self.assertEqual((0, False, False), (ctx["reports"], ctx["call"], ctx["has_pending"]))


class MetricTests(unittest.TestCase):
    PAIRS = ([("fraud", "high")] * 6 + [("fraud", "medium")] * 2 + [("legitimate", "high")] * 2
             + [("legitimate", "low")] * 9 + [("legitimate", "medium")] + [("ambiguous", "high")] * 5)

    def test_hand_checked_values(self):
        m = ev.metrics(self.PAIRS, "high")
        self.assertEqual((20, 6, 2, 2, 10), (m["n"], m["tp"], m["fp"], m["fn"], m["tn"]))
        for name, value in {"accuracy": .8, "precision": .75, "recall": .75, "f1": .75, "false_positive_rate": 2 / 12}.items():
            self.assertAlmostEqual(value, m[name])
        review = ev.metrics(self.PAIRS, "medium")
        self.assertEqual((8, 3, 0, 9), (review["tp"], review["fp"], review["fn"], review["tn"]))

    def test_empty_and_missing_predictions(self):
        m = ev.metrics([("fraud", None)], "high")
        self.assertEqual(0, m["n"])
        self.assertIsNone(m["precision"])

    def test_wilson_interval(self):
        low, high = ev.wilson(5, 10)
        self.assertAlmostEqual(.2366, low, 3)
        self.assertAlmostEqual(.7634, high, 3)

    def test_confusion_includes_ambiguous(self):
        table = ev.confusion(self.PAIRS)
        self.assertEqual({"low": 0, "medium": 0, "high": 5}, table["ambiguous"])
        self.assertEqual(len(self.PAIRS), sum(sum(r.values()) for r in table.values()))


class RunTests(unittest.TestCase):
    def test_rules_run_is_offline_and_repeatable(self):
        rows = ev.load("dev")[:12]
        with patch.dict(os.environ, {"OPENROUTER_API_KEY": "synthetic-test-key"}), \
                patch("httpx.Client", side_effect=AssertionError("network used")):
            first, second = ev.run_rules(rows), ev.run_rules(rows)
        self.assertEqual(first, second)
        self.assertTrue(all(p["llm"] is None and p["final"] == p["rules"] for p in first))

    def test_report_separates_detectors_and_counts_failures(self):
        predictions = {s: [{"id": r["id"], "rules": "medium", "llm": None if i == 0 else "high", "final": "high", "signals": [],
                            "llm_summary": None, "failure": "timeout" if i == 0 else None, "requests": 1, "cost": .001,
                            "latency_ms": 1000} for i, r in enumerate(ev.load(s))] for s in ev.SPLITS}
        text = ev.report({"created": "now", "model": "test/model", "dataset": {s: ev.fingerprint(s) for s in ev.SPLITS},
                          "predictions": predictions})
        for part in ("Rules only", "LLM verdict only", "Final system", "timeout ×2", "Synthetic data only", "not an estimate of real-world"):
            self.assertIn(part, text)

    def test_saved_results_match_the_dataset(self):
        for path in ev.RESULTS.glob("*.json"):
            run = json.loads(path.read_text(encoding="utf-8"))
            for s in ev.SPLITS:
                self.assertEqual(ev.fingerprint(s), run["dataset"][s], path.name)
                self.assertEqual([r["id"] for r in ev.load(s)], [p["id"] for p in run["predictions"][s]])


if __name__ == "__main__":
    unittest.main()
