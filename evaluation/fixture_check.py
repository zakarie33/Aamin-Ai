"""Follow-ups to the live evaluation, on how much the sender name matters. Spends a little credit.

    python -m evaluation.fixture_check           five genuine credit notices that caused false alarms, rerun with the
                                                 ledger payer corrected, then with an official-looking sender name too
    python -m evaluation.fixture_check --spoof   every scam from a verified sender, sent under that official name

The dataset and the main results are left as they were.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv

from evaluation import evaluate as ev

IDS, REPEATS = ("D001", "D002", "D019", "H001", "H002"), 3


def run(jobs, name):
    with ThreadPoolExecutor(12) as pool:
        done = list(pool.map(lambda job: {"variant": job[0], **ev.predict(job[1])}, jobs))
    (ev.RESULTS / f"{name}.jsonl").write_text("".join(json.dumps(d, ensure_ascii=False) + "\n" for d in done), encoding="utf-8")
    print("cost", round(sum(d["cost"] or 0 for d in done), 3))
    return done


def main():
    load_dotenv(ev.ROOT.parent / ".env")
    rows = {r["id"]: r for s in ev.SPLITS for r in ev.load(s)}
    if "--spoof" in sys.argv:
        scams = [r for r in rows.values() if r["label"] == "fraud" and r["verified_sender"]]
        done = run([("spoofed_official_sender", {**r, "sender": "DEMO-OFFICIAL"}) for r in scams], "spoof_check")
        print({d["id"]: (d["rules"], d["llm"], d["final"]) for d in done})
        return
    jobs = []
    for i in IDS:
        payer = re.search(r"DEMO-\d+", rows[i]["text"]).group()
        fixed = {**rows[i], "credits": [{**c, "payer": payer} for c in rows[i]["credits"]]}
        jobs += [("original", rows[i]), ("payer_corrected", fixed), ("payer_and_official_sender", {**fixed, "sender": "DEMO-OFFICIAL"})] * REPEATS
    done = run(jobs, "fixture_check")
    for variant in ("original", "payer_corrected", "payer_and_official_sender"):
        print(variant, {i: [d["llm"] for d in done if d["id"] == i and d["variant"] == variant] for i in IDS})


if __name__ == "__main__":
    main()
