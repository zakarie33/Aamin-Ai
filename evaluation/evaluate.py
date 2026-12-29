"""Measure the fraud detectors on the synthetic labelled dataset.

    python -m evaluation.evaluate           local rules only, no network
    python -m evaluation.evaluate --live    also run the OpenRouter agent (spends credit)
    python -m evaluation.evaluate --rebuild rewrite the live report from saved results, no network

Every message is investigated on its own, without case history. Nothing is written to the demo database.
"""
import argparse
import hashlib
import json
import math
import os
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

from backend import agent
from backend.scenarios import create_context

ROOT = Path(__file__).parent
DATA, RESULTS = ROOT / "data", ROOT / "results"
SPLITS = ("dev", "heldout")
RISKS = ("low", "medium", "high")
LABELS = ("legitimate", "ambiguous", "fraud")


def load(split):
    return [json.loads(line) for line in (DATA / f"{split}.jsonl").read_text(encoding="utf-8").splitlines()]


def fingerprint(split):
    text = (DATA / f"{split}.jsonl").read_text(encoding="utf-8")  # newline-independent
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def context(row):
    """The investigation input. Labels, categories and IDs are deliberately left out."""
    return create_context("pin_request", row["text"], None, True, {
        "title": "Evaluation message", "customer": "DEMO-100", "sender": row["sender"],
        "verified_sender": row["verified_sender"], "reports": 0, "call": False, "call_count": 0, "has_pending": False,
        "ledger": [{"id": f"TX-{i}", "direction": "incoming", "status": "completed", "amount": c["amount"],
                    "counterparty": c["payer"]} for i, c in enumerate(row["credits"], 1)]})


def predict(row):
    result = agent.analyze(context(row))
    verdicts, usage = result["verdicts"], result["usage"] or {}
    llm = verdicts["llm"] if verdicts["llm"].get("risk") else None
    return {"id": row["id"], "rules": verdicts["rules"]["risk"], "llm": llm["risk"] if llm else None,
            "final": result["risk"], "signals": [s["code"] for s in verdicts["rules"]["signals"]],
            "llm_summary": llm["summary"] if llm else None, "failure": usage.get("failure_code"),
            "requests": usage.get("requests", 0), "cost": usage.get("cost"), "latency_ms": usage.get("latency_ms")}


def run_rules(rows):
    with patch.dict(os.environ, {"OPENROUTER_API_KEY": ""}):
        return [predict(row) for row in rows]


def run_live(rows, workers):
    with ThreadPoolExecutor(workers) as pool:
        return list(pool.map(predict, rows))


def ratio(top, bottom):
    return top / bottom if bottom else None


def wilson(hits, total):
    """95% interval for a proportion."""
    if not total:
        return None
    z, p = 1.96, hits / total
    middle = p + z * z / (2 * total)
    spread = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total))
    return [max(0.0, (middle - spread) / (1 + z * z / total)), min(1.0, (middle + spread) / (1 + z * z / total))]


def metrics(pairs, threshold):
    """`pairs` is (label, risk). Ambiguous messages have no right yes/no answer, so they are left out."""
    count = Counter()
    for label, risk in pairs:
        if label != "ambiguous" and risk is not None:
            flagged = RISKS.index(risk) >= RISKS.index(threshold)
            count[("tp" if flagged else "fn") if label == "fraud" else ("fp" if flagged else "tn")] += 1
    tp, fp, fn, tn = (count[k] for k in ("tp", "fp", "fn", "tn"))
    return {"n": tp + fp + fn + tn, "tp": tp, "fp": fp, "fn": fn, "tn": tn,
            "accuracy": ratio(tp + tn, tp + fp + fn + tn), "precision": ratio(tp, tp + fp), "recall": ratio(tp, tp + fn),
            "f1": ratio(2 * tp, 2 * tp + fp + fn), "false_positive_rate": ratio(fp, fp + tn),
            "accuracy_ci": wilson(tp + tn, tp + fp + fn + tn), "recall_ci": wilson(tp, tp + fn),
            "precision_ci": wilson(tp, tp + fp)}


def confusion(pairs):
    counts = Counter(pairs)
    return {label: {risk: counts[(label, risk)] for risk in RISKS} for label in LABELS}


def pct(value):
    return "n/a" if value is None else f"{value * 100:.1f}%"


def interval(value):
    return "n/a" if value is None else f"{value[0] * 100:.0f}–{value[1] * 100:.0f}%"


NAMES = {"rules": "Rules only", "llm": "LLM verdict only", "final": "Final system (rules + LLM)"}


def report(run):
    rows = {s: {r["id"]: r for r in load(s)} for s in SPLITS}
    preds = run["predictions"]
    systems = ["rules", "llm", "final"] if run["model"] else ["rules"]

    def pairs(split, system, keep=lambda r: True):
        return [(rows[split][p["id"]]["label"], p[system]) for p in preds[split]
                if p[system] is not None and keep(rows[split][p["id"]])]
    out = ["# Fraud detection evaluation", "",
           "> **Synthetic data only.** These figures describe 150 invented messages. They are not an estimate of real-world",
           "> accuracy and must not be quoted as one.", "",
           f"Generated {run['created']} by `python -m evaluation.evaluate{' --live' if run['model'] else ''}`. "
           + (f"Model: `{run['model']}`, one run per message." if run["model"] else "The LLM agent was not run."), "",
           "## How to read this", "",
           "- **Fraud alarm** counts a message as fraud when risk is **high**. This is the main measure.",
           "- **Any review** counts **medium or high**. It shows how much is caught if an analyst reads every medium case, and how many",
           "  harmless messages they must read. By policy an unverified sender is never cleared by the rules, so this is expected to be high.",
           "- Ambiguous messages have no correct yes/no answer. They are left out of the scores and shown in the confusion matrices.",
           "- A false positive is a legitimate message flagged; a false negative is a scam not flagged.",
           "- *LLM verdict only* is the model's own answer after using the investigation tools. The rules cannot be lowered by it, so the",
           "  final system takes the higher of the two.", ""]
    if run.get("findings"):
        out += ["## Findings from this run", "", *[f"- {x}" for x in run["findings"]], ""]
    for split, title in (("heldout", "Held-out results (main result)"), ("dev", "Development results")):
        out += [f"## {title}", ""]
        for threshold, name in (("high", "Fraud alarm (high)"), ("medium", "Any review (medium or high)")):
            out += [f"### {name}", "", "| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |",
                    "|---|---|---|---|---|---|---|---|"]
            entries = [(NAMES[s], metrics(pairs(split, s), threshold)) for s in systems]
            if threshold == "high":
                entries.append(("*Baseline: flag every unverified sender*", metrics(
                    [(r["label"], "low" if r["verified_sender"] else "high") for r in rows[split].values()], "high")))
            for label, m in entries:
                out.append(f"| {label} | {m['n']} | {pct(m['accuracy'])} | {pct(m['precision'])} | {pct(m['recall'])} | {pct(m['f1'])} "
                           f"| {m['fp']} of {m['fp'] + m['tn']} | {m['fn']} of {m['fn'] + m['tp']} |")
            out.append("")
            if threshold == "high":
                out += ["95% intervals (sampling error only): " + "; ".join(
                    f"{label}: accuracy {interval(m['accuracy_ci'])}, precision {interval(m['precision_ci'])}, recall {interval(m['recall_ci'])}"
                    for label, m in entries[:-1]) + ".", ""]
        out += ["### Confusion matrices", ""]
        for system in systems:
            table = confusion(pairs(split, system))
            out += [f"**{NAMES[system]}**", "", "| Actual label | Low | Medium | High |", "|---|---|---|---|"]
            out += [f"| {label.capitalize()} | " + " | ".join(str(table[label][r]) for r in RISKS) + " |" for label in LABELS]
            out.append("")
    out += ["## Held-out breakdown", "", "Scams given a fraud alarm (high), by group:", "",
            "| Group | " + " | ".join(NAMES[s] for s in systems) + " |", "|---|" + "---|" * len(systems)]
    fraud = [r for r in rows["heldout"].values() if r["label"] == "fraud"]
    groups = [(c.replace("_", " ").capitalize() + (" (unseen patterns)" if c == "novel" else ""), lambda r, c=c: r["category"] == c)
              for c in dict.fromkeys(r["category"] for r in fraud)]
    groups += [({"so": "Somali", "en": "English", "mixed": "Mixed Somali-English"}[x], lambda r, x=x: r["language"] == x)
               for x in ("so", "en", "mixed")]
    groups += [("Spelling variants", lambda r: r["spelling_variant"]), ("Verified (spoofed) sender", lambda r: r["verified_sender"])]
    for name, keep in groups:
        cells = []
        for s in systems:
            m = metrics(pairs("heldout", s, lambda r: r["label"] == "fraud" and keep(r)), "high")
            cells.append(f"{m['tp']} of {m['n']}")
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    out += ["", "## Held-out errors", "", "Messages where a detector's fraud alarm was wrong. Verdicts are shown for each detector.", "",
            "| ID | Actual | Category | " + " | ".join(NAMES[s] for s in systems) + " | Message |", "|---|---|---|" + "---|" * (len(systems) + 1)]
    for p in preds["heldout"]:
        r = rows["heldout"][p["id"]]
        if r["label"] != "ambiguous" and any(p[s] is not None and (p[s] == "high") != (r["label"] == "fraud") for s in systems):
            out.append(f"| {r['id']} | {r['label']} | {r['category']} | " + " | ".join(p[s] or "failed" for s in systems)
                       + " | " + r["text"].replace("|", "/") + " |")
    if run["model"]:
        every = [p for s in SPLITS for p in preds[s]]
        times = sorted(p["latency_ms"] for p in every if p["latency_ms"] is not None)
        failed = [p for p in every if p["llm"] is None]
        out += ["", "## Live run", "", f"- Completed: {len(every) - len(failed)} of {len(every)}. Failures: "
                + (", ".join(f"{k} ×{v}" for k, v in Counter(p["failure"] for p in failed).items()) or "none")
                + ". Failed runs are excluded from *LLM verdict only*; the final system falls back to the rules.",
                f"- Requests: {sum(p['requests'] for p in every)}. Reported cost: ${sum(p['cost'] or 0 for p in every):.3f}.",
                f"- Median time per message: {times[len(times) // 2] / 1000:.1f} s; slowest: {times[-1] / 1000:.1f} s." if times else "- No timing recorded."]
    out += ["", "## Method and limits", "",
            "- 60 development and 90 held-out messages. Dataset hashes (SHA-256): "
            + ", ".join(f"{s} `{run['dataset'][s][:16]}`" for s in SPLITS) + ".",
            "- The held-out messages and labels were written before any detector was run on them, and no detector was changed in response.",
            "  Use development data for tuning. Once held-out errors have been used to change a detector, a new held-out set is needed.",
            "- The same AI assistant wrote the detection rules, the messages and the labels. The held-out set is therefore less independent",
            "  than one written by other people, and results may be optimistic.",
            "- Notices about money the customer *sent* or spent (D003, D004, D020, H003, H004) have no matching ledger record, because the",
            "  simulator's ledger check covers incoming credits only. A false alarm on these is partly a gap in the simulation. They were",
            "  left unchanged because editing held-out data after seeing results would bias it.",
            "- In credit notices D001, D002, D019, H001 and H002 the ledger payer (DEMO-499) differs from the payer named in the SMS. This is a",
            "  fixture mistake found after the run. It was also left unchanged.",
            "- Labels and Somali wording have **not** been reviewed by a fluent speaker.",
            "- Each message has a synthetic sender and ledger. Prior reports, calls, pending transfers and case history are switched off for",
            "  every message so they cannot give away the label. This also means the wider agent (memory, event correlation) is not measured.",
            "- Most scams have an unverified sender (as intended for the simulation), so sender status itself carries information. The baseline",
            "  row shows how far that alone would get.",
            "- The share of scams here is far higher than in real traffic. Real precision would be lower at the same error rates.",
            "- The intervals cover sampling error within this dataset only. Live model answers can also vary between runs.", ""]
    return "\n".join(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--live", action="store_true", help="also run the OpenRouter agent; spends credit")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--rebuild", action="store_true", help="rewrite the live report from saved results")
    args = parser.parse_args()
    if args.rebuild:
        run = json.loads((RESULTS / "live.json").read_text(encoding="utf-8"))
        (ROOT / "REPORT.md").write_text(report(run), encoding="utf-8")
        return
    if args.live:
        from dotenv import load_dotenv
        load_dotenv(ROOT.parent / ".env")
        if not agent.api_key():
            sys.exit("--live needs OPENROUTER_API_KEY in .env")
    run = {"created": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"), "model": agent.model_name() if args.live else None,
           "dataset": {s: fingerprint(s) for s in SPLITS}, "predictions": {}}
    for split in SPLITS:
        rows = load(split)
        run["predictions"][split] = run_live(rows, args.workers) if args.live else run_rules(rows)
    name = "live" if args.live else "rules"
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / f"{name}.json").write_text(json.dumps(run, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    target = ROOT / ("REPORT.md" if args.live else "REPORT-rules.md")
    target.write_text(report(run), encoding="utf-8")
    print(f"Wrote {target}")


if __name__ == "__main__":
    main()
