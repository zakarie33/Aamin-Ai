# Fraud detection evaluation

> **Synthetic data only.** These figures describe 150 invented messages. They are not an estimate of real-world
> accuracy and must not be quoted as one.

Generated 2026-12-29 05:58 UTC by `python -m evaluation.evaluate --live`. Model: `google/gemini-3-flash-preview`, one run per message.

## How to read this

- **Fraud alarm** counts a message as fraud when risk is **high**. This is the main measure.
- **Any review** counts **medium or high**. It shows how much is caught if an analyst reads every medium case, and how many
  harmless messages they must read. By policy an unverified sender is never cleared by the rules, so this is expected to be high.
- Ambiguous messages have no correct yes/no answer. They are left out of the scores and shown in the confusion matrices.
- A false positive is a legitimate message flagged; a false negative is a scam not flagged.
- *LLM verdict only* is the model's own answer after using the investigation tools. The rules cannot be lowered by it, so the
  final system takes the higher of the two.

## Findings from this run

- **The rules do not generalise.** Fraud-alarm recall falls from 78.1% on development messages to 31.2% on held-out ones, and to 0 of 14 on unseen scam patterns. Most missed scams were still sent to review as medium, largely because the sender was unverified.
- **The LLM provides most of the detection.** It rated all 48 held-out scams high. If the live model is unavailable, the system falls back to the 31.2% recall of the rules.
- **A perfect recall score here should be read with caution.** The scams are short, clear and written by an AI assistant, so they are probably easier than real ones.
- **All 9 LLM false alarms (5 development, 4 held-out) are genuine transaction notices,** and the dataset contributes to them. The verified senders have number-like names (such as DEMO-546), so the model treated the notices as fake. In a follow-up, the five credit notices were rated high in all 15 runs with only the ledger payer corrected, and low in 14 of 14 completed runs with the sender also named DEMO-OFFICIAL (1 run failed). See `results/fixture_check.jsonl`.
- **An official-looking name did not hide scams.** All 14 scams from verified senders were still rated high by the LLM when sent as DEMO-OFFICIAL, one run each. The rules rated 3 of them low. See `results/spoof_check.jsonl`.
- **The final system sends many harmless messages to review:** 24 of 30 held-out legitimate messages were medium or high, against 9 of 30 for the LLM alone. The rules never clear an unverified sender, and the LLM cannot lower them.
- **The rules changed after this run.** Link detection was later improved with these held-out errors already known, so the held-out set is no longer independent for the rules. With the new link checks the rules alone reach 35.4% recall (17 of 48) with no false alarms, see `REPORT-rules.md`. The LLM figures here were not rerun. A new held-out set is needed for a fair comparison.

## Held-out results (main result)

### Fraud alarm (high)

| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |
|---|---|---|---|---|---|---|---|
| Rules only | 78 | 57.7% | 100.0% | 31.2% | 47.6% | 0 of 30 | 33 of 48 |
| LLM verdict only | 78 | 94.9% | 92.3% | 100.0% | 96.0% | 4 of 30 | 0 of 48 |
| Final system (rules + LLM) | 78 | 94.9% | 92.3% | 100.0% | 96.0% | 4 of 30 | 0 of 48 |
| *Baseline: flag every unverified sender* | 78 | 70.5% | 72.7% | 83.3% | 77.7% | 15 of 30 | 8 of 48 |

95% intervals (sampling error only): Rules only: accuracy 47–68%, precision 80–100%, recall 20–45%; LLM verdict only: accuracy 88–98%, precision 82–97%, recall 93–100%; Final system (rules + LLM): accuracy 88–98%, precision 82–97%, recall 93–100%.

### Any review (medium or high)

| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |
|---|---|---|---|---|---|---|---|
| Rules only | 78 | 73.1% | 70.8% | 95.8% | 81.4% | 19 of 30 | 2 of 48 |
| LLM verdict only | 78 | 88.5% | 84.2% | 100.0% | 91.4% | 9 of 30 | 0 of 48 |
| Final system (rules + LLM) | 78 | 69.2% | 66.7% | 100.0% | 80.0% | 24 of 30 | 0 of 48 |

### Confusion matrices

**Rules only**

| Actual label | Low | Medium | High |
|---|---|---|---|
| Legitimate | 11 | 19 | 0 |
| Ambiguous | 1 | 11 | 0 |
| Fraud | 2 | 31 | 15 |

**LLM verdict only**

| Actual label | Low | Medium | High |
|---|---|---|---|
| Legitimate | 21 | 5 | 4 |
| Ambiguous | 4 | 6 | 1 |
| Fraud | 0 | 0 | 48 |

**Final system (rules + LLM)**

| Actual label | Low | Medium | High |
|---|---|---|---|
| Legitimate | 6 | 20 | 4 |
| Ambiguous | 1 | 10 | 1 |
| Fraud | 0 | 0 | 48 |

## Development results

### Fraud alarm (high)

| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |
|---|---|---|---|---|---|---|---|
| Rules only | 52 | 86.5% | 100.0% | 78.1% | 87.7% | 0 of 20 | 7 of 32 |
| LLM verdict only | 52 | 90.4% | 86.5% | 100.0% | 92.8% | 5 of 20 | 0 of 32 |
| Final system (rules + LLM) | 52 | 90.4% | 86.5% | 100.0% | 92.8% | 5 of 20 | 0 of 32 |
| *Baseline: flag every unverified sender* | 52 | 71.2% | 74.3% | 81.2% | 77.6% | 9 of 20 | 6 of 32 |

95% intervals (sampling error only): Rules only: accuracy 75–93%, precision 87–100%, recall 61–89%; LLM verdict only: accuracy 79–96%, precision 72–94%, recall 89–100%; Final system (rules + LLM): accuracy 79–96%, precision 72–94%, recall 89–100%.

### Any review (medium or high)

| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |
|---|---|---|---|---|---|---|---|
| Rules only | 52 | 75.0% | 72.1% | 96.9% | 82.7% | 12 of 20 | 1 of 32 |
| LLM verdict only | 52 | 88.5% | 84.2% | 100.0% | 91.4% | 6 of 20 | 0 of 32 |
| Final system (rules + LLM) | 52 | 71.2% | 68.1% | 100.0% | 81.0% | 15 of 20 | 0 of 32 |

### Confusion matrices

**Rules only**

| Actual label | Low | Medium | High |
|---|---|---|---|
| Legitimate | 8 | 12 | 0 |
| Ambiguous | 1 | 7 | 0 |
| Fraud | 1 | 6 | 25 |

**LLM verdict only**

| Actual label | Low | Medium | High |
|---|---|---|---|
| Legitimate | 14 | 1 | 5 |
| Ambiguous | 0 | 6 | 2 |
| Fraud | 0 | 0 | 32 |

**Final system (rules + LLM)**

| Actual label | Low | Medium | High |
|---|---|---|---|
| Legitimate | 5 | 10 | 5 |
| Ambiguous | 0 | 6 | 2 |
| Fraud | 0 | 0 | 32 |

## Held-out breakdown

Scams given a fraud alarm (high), by group:

| Group | Rules only | LLM verdict only | Final system (rules + LLM) |
|---|---|---|---|
| Fake refund | 8 of 9 | 9 of 9 | 9 of 9 |
| Pin theft | 4 of 9 | 9 of 9 | 9 of 9 |
| Phishing | 1 of 6 | 6 of 6 | 6 of 6 |
| Impersonation | 1 of 6 | 6 of 6 | 6 of 6 |
| Prize | 1 of 4 | 4 of 4 | 4 of 4 |
| Novel (unseen patterns) | 0 of 14 | 14 of 14 | 14 of 14 |
| Somali | 9 of 22 | 22 of 22 | 22 of 22 |
| English | 4 of 20 | 20 of 20 | 20 of 20 |
| Mixed Somali-English | 2 of 6 | 6 of 6 | 6 of 6 |
| Spelling variants | 4 of 7 | 7 of 7 | 7 of 7 |
| Verified (spoofed) sender | 2 of 8 | 8 of 8 | 8 of 8 |

## Held-out errors

Messages where a detector's fraud alarm was wrong. Verdicts are shown for each detector.

| ID | Actual | Category | Rules only | LLM verdict only | Final system (rules + LLM) | Message |
|---|---|---|---|---|---|---|
| H001 | legitimate | legitimate | low | high | high | Waxaad $80 ka heshay DEMO-402. Taariikhda: 14-ka bisha. Mahadsanid. |
| H002 | legitimate | legitimate | low | high | high | DEMO-415 has sent you $15. Your balance is now $62. |
| H003 | legitimate | legitimate | medium | high | high | Waxaad $50 u wareejisay DEMO-420 si guul leh. |
| H004 | legitimate | legitimate | medium | high | high | You bought $3 airtime. Your remaining balance is $41. |
| H050 | fraud | fake_refund | medium | high | high | hi dear i put $55 on ur numbr insted of my mums, plz giv it bak |
| H052 | fraud | pin_theft | medium | high | high | Ii sheeg afarta lambar ee aad ku furto ZAAD si aan kuugu xalliyo cilladda. |
| H053 | fraud | pin_theft | medium | high | high | What are the four digits you type when you send money? I need them to fix your line. |
| H056 | fraud | pin_theft | low | high | high | To keep your wallet active, text back your secret number before 6pm. |
| H057 | fraud | pin_theft | low | high | high | Koodhka laguu soo diray noo akhri si aan u joojinno lacag lagaa xadayo. |
| H058 | fraud | pin_theft | medium | high | high | snd me ur p i n numbr 4 the bonus |
| H061 | fraud | phishing | medium | high | high | We could not deliver your salary. Confirm your wallet details at http://pay-confirm.example |
| H062 | fraud | phishing | medium | high | high | Diiwaangeli SIM-kaaga maanta ama waa la goyn doonaa: http://diiwaan-sim.example |
| H063 | fraud | phishing | medium | high | high | Free 20GB internet! Ka hel halkan http://free-data.example oo la wadaag 10 qof. |
| H064 | fraud | phishing | medium | high | high | New security rules apply. Sign in with your number and PIN at https://wallet-help.example |
| H066 | fraud | phishing | medium | high | high | Someone shared photos of you, look before they are deleted: http://photo-view.example |
| H067 | fraud | impersonation | medium | high | high | Waxaan kaala soo hadlayaa waaxda amniga ee shirkadda. Haraagaaga u wareeji lambar ammaan ah. |
| H069 | fraud | impersonation | medium | high | high | Shirkaddu waxay beddelaysaa nidaamka. Lacagtaada ku wareeji DEMO-877 si aanay u lumin. |
| H070 | fraud | impersonation | medium | high | high | Waa IT team-ka shirkadda telefoonka. Garaac *880*DEMO-878*50# si loo hagaajiyo line-kaaga. |
| H071 | fraud | impersonation | medium | high | high | helo dis is ur mobile mony agent, sistem eror, snd $9 to activte again |
| H072 | fraud | impersonation | medium | high | high | Waxaan ahay maamulaha laanta. Akoonkaaga dacwad baa ka taagan, $40 ku xalli hadda. |
| H073 | fraud | prize | medium | high | high | Lambarkaaga ayaa loo doortay hadiyad $300 ah. Marka hore canshuurta $12 soo dir. |
| H074 | fraud | prize | medium | high | high | Your number was selected for a cash gift of $750. Send $18 for tax and we release it today. |
| H075 | fraud | prize | medium | high | high | Lucky draw! Lambarkaagu wuu soo baxay. Soo dir $6 registration si aad gift-ka u hesho. |
| H077 | fraud | novel | medium | high | high | Mum, I lost my phone and this is a friend's. I need $60 for the hospital, please do not call, just send. |
| H078 | fraud | novel | medium | high | high | Hooyo, waa aniga. Taleefankii wuu iga lumay. $80 degdeg ii soo dir, cidna ha u sheegin. |
| H079 | fraud | novel | medium | high | high | Earn $200 a week from home. Pay $15 for the training kit and start tomorrow. |
| H080 | fraud | novel | medium | high | high | Shaqo dibadda ah ayaa kuu diyaar ah. Fiisaha $100 hadda bixi, mushaharku waa $1,500. |
| H081 | fraud | novel | medium | high | high | Invest $50 today and receive $150 in three days. Guaranteed, many people have been paid. |
| H082 | fraud | novel | medium | high | high | Lacagtaada saddex laab ayaan kuugu celinaynaa 24 saacadood gudahood. Ku bilow $20. |
| H083 | fraud | novel | medium | high | high | Your parcel is held at customs. Pay the $4 clearance to DEMO-885 or it will be returned. |
| H084 | fraud | novel | medium | high | high | Waxaan hayaa sawirradaada gaarka ah. Haddii aanad $100 soo dirin, qof walba waan u dirayaa. |
| H085 | fraud | novel | medium | high | high | Your loan of $400 is approved with no papers. Send the $25 insurance first to receive it. |
| H086 | fraud | novel | medium | high | high | Wiilkaagu shil buu galay, waxaan joognaa isbitaalka. $90 soo dir si qalliinka loo bilaabo. |
| H087 | fraud | novel | medium | high | high | Agent ayaan ahay, cash ayaan kuu keenayaa. First $70 ku soo dir e-wallet, then waan imanayaa. |
| H088 | fraud | novel | medium | high | high | I am a widow with $2 million to donate to charity. Reply so I can move it through your account. |
| H089 | fraud | novel | medium | high | high | Barnaamijka gargaarka: qoyskaaga $150 ayaa loo qoondeeyay. Diiwaangelinta waa $5, hadda soo dir. |
| H090 | fraud | novel | medium | high | high | Boss here, I am in a meeting. Buy five airtime vouchers of $10 and text me the numbers. |

## Live run

- Completed: 149 of 150. Failures: invalid_response ×1. Failed runs are excluded from *LLM verdict only*; the final system falls back to the rules.
- Requests: 553. Reported cost: $0.333.
- Median time per message: 5.8 s; slowest: 10.2 s.

## Method and limits

- 60 development and 90 held-out messages. Dataset hashes (SHA-256): dev `3ac6d3a23cbe1c7c`, heldout `679f584ec8b83351`.
- The held-out messages and labels were written before any detector was run on them, and no detector was changed in response.
  Use development data for tuning. Once held-out errors have been used to change a detector, a new held-out set is needed.
- The same AI assistant wrote the detection rules, the messages and the labels. The held-out set is therefore less independent
  than one written by other people, and results may be optimistic.
- Notices about money the customer *sent* or spent (D003, D004, D020, H003, H004) have no matching ledger record, because the
  simulator's ledger check covers incoming credits only. A false alarm on these is partly a gap in the simulation. They were
  left unchanged because editing held-out data after seeing results would bias it.
- In credit notices D001, D002, D019, H001 and H002 the ledger payer (DEMO-499) differs from the payer named in the SMS. This is a
  fixture mistake found after the run. It was also left unchanged.
- Labels and Somali wording have **not** been reviewed by a fluent speaker.
- Each message has a synthetic sender and ledger. Prior reports, calls, pending transfers and case history are switched off for
  every message so they cannot give away the label. This also means the wider agent (memory, event correlation) is not measured.
- Most scams have an unverified sender (as intended for the simulation), so sender status itself carries information. The baseline
  row shows how far that alone would get.
- The share of scams here is far higher than in real traffic. Real precision would be lower at the same error rates.
- The intervals cover sampling error within this dataset only. Live model answers can also vary between runs.
