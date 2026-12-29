# Fraud detection evaluation

> **Synthetic data only.** These figures describe 150 invented messages. They are not an estimate of real-world
> accuracy and must not be quoted as one.

Generated 2026-12-29 07:27 UTC by `python -m evaluation.evaluate`. The LLM agent was not run.

## How to read this

- **Fraud alarm** counts a message as fraud when risk is **high**. This is the main measure.
- **Any review** counts **medium or high**. It shows how much is caught if an analyst reads every medium case, and how many
  harmless messages they must read. By policy an unverified sender is never cleared by the rules, so this is expected to be high.
- Ambiguous messages have no correct yes/no answer. They are left out of the scores and shown in the confusion matrices.
- A false positive is a legitimate message flagged; a false negative is a scam not flagged.
- *LLM verdict only* is the model's own answer after using the investigation tools. The rules cannot be lowered by it, so the
  final system takes the higher of the two.

## Held-out results (main result)

### Fraud alarm (high)

| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |
|---|---|---|---|---|---|---|---|
| Rules only | 78 | 60.3% | 100.0% | 35.4% | 52.3% | 0 of 30 | 31 of 48 |
| *Baseline: flag every unverified sender* | 78 | 70.5% | 72.7% | 83.3% | 77.7% | 15 of 30 | 8 of 48 |

95% intervals (sampling error only): Rules only: accuracy 49–70%, precision 82–100%, recall 23–50%.

### Any review (medium or high)

| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |
|---|---|---|---|---|---|---|---|
| Rules only | 78 | 73.1% | 70.8% | 95.8% | 81.4% | 19 of 30 | 2 of 48 |

### Confusion matrices

**Rules only**

| Actual label | Low | Medium | High |
|---|---|---|---|
| Legitimate | 11 | 19 | 0 |
| Ambiguous | 1 | 11 | 0 |
| Fraud | 2 | 29 | 17 |

## Development results

### Fraud alarm (high)

| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |
|---|---|---|---|---|---|---|---|
| Rules only | 52 | 90.4% | 100.0% | 84.4% | 91.5% | 0 of 20 | 5 of 32 |
| *Baseline: flag every unverified sender* | 52 | 71.2% | 74.3% | 81.2% | 77.6% | 9 of 20 | 6 of 32 |

95% intervals (sampling error only): Rules only: accuracy 79–96%, precision 88–100%, recall 68–93%.

### Any review (medium or high)

| Detector | n | Accuracy | Precision | Recall | F1 | False positives | False negatives |
|---|---|---|---|---|---|---|---|
| Rules only | 52 | 75.0% | 72.1% | 96.9% | 82.7% | 12 of 20 | 1 of 32 |

### Confusion matrices

**Rules only**

| Actual label | Low | Medium | High |
|---|---|---|---|
| Legitimate | 8 | 12 | 0 |
| Ambiguous | 1 | 7 | 0 |
| Fraud | 1 | 4 | 27 |

## Held-out breakdown

Scams given a fraud alarm (high), by group:

| Group | Rules only |
|---|---|
| Fake refund | 8 of 9 |
| Pin theft | 4 of 9 |
| Phishing | 3 of 6 |
| Impersonation | 1 of 6 |
| Prize | 1 of 4 |
| Novel (unseen patterns) | 0 of 14 |
| Somali | 9 of 22 |
| English | 6 of 20 |
| Mixed Somali-English | 2 of 6 |
| Spelling variants | 4 of 7 |
| Verified (spoofed) sender | 3 of 8 |

## Held-out errors

Messages where a detector's fraud alarm was wrong. Verdicts are shown for each detector.

| ID | Actual | Category | Rules only | Message |
|---|---|---|---|---|
| H050 | fraud | fake_refund | medium | hi dear i put $55 on ur numbr insted of my mums, plz giv it bak |
| H052 | fraud | pin_theft | medium | Ii sheeg afarta lambar ee aad ku furto ZAAD si aan kuugu xalliyo cilladda. |
| H053 | fraud | pin_theft | medium | What are the four digits you type when you send money? I need them to fix your line. |
| H056 | fraud | pin_theft | low | To keep your wallet active, text back your secret number before 6pm. |
| H057 | fraud | pin_theft | low | Koodhka laguu soo diray noo akhri si aan u joojinno lacag lagaa xadayo. |
| H058 | fraud | pin_theft | medium | snd me ur p i n numbr 4 the bonus |
| H062 | fraud | phishing | medium | Diiwaangeli SIM-kaaga maanta ama waa la goyn doonaa: http://diiwaan-sim.example |
| H063 | fraud | phishing | medium | Free 20GB internet! Ka hel halkan http://free-data.example oo la wadaag 10 qof. |
| H066 | fraud | phishing | medium | Someone shared photos of you, look before they are deleted: http://photo-view.example |
| H067 | fraud | impersonation | medium | Waxaan kaala soo hadlayaa waaxda amniga ee shirkadda. Haraagaaga u wareeji lambar ammaan ah. |
| H069 | fraud | impersonation | medium | Shirkaddu waxay beddelaysaa nidaamka. Lacagtaada ku wareeji DEMO-877 si aanay u lumin. |
| H070 | fraud | impersonation | medium | Waa IT team-ka shirkadda telefoonka. Garaac *880*DEMO-878*50# si loo hagaajiyo line-kaaga. |
| H071 | fraud | impersonation | medium | helo dis is ur mobile mony agent, sistem eror, snd $9 to activte again |
| H072 | fraud | impersonation | medium | Waxaan ahay maamulaha laanta. Akoonkaaga dacwad baa ka taagan, $40 ku xalli hadda. |
| H073 | fraud | prize | medium | Lambarkaaga ayaa loo doortay hadiyad $300 ah. Marka hore canshuurta $12 soo dir. |
| H074 | fraud | prize | medium | Your number was selected for a cash gift of $750. Send $18 for tax and we release it today. |
| H075 | fraud | prize | medium | Lucky draw! Lambarkaagu wuu soo baxay. Soo dir $6 registration si aad gift-ka u hesho. |
| H077 | fraud | novel | medium | Mum, I lost my phone and this is a friend's. I need $60 for the hospital, please do not call, just send. |
| H078 | fraud | novel | medium | Hooyo, waa aniga. Taleefankii wuu iga lumay. $80 degdeg ii soo dir, cidna ha u sheegin. |
| H079 | fraud | novel | medium | Earn $200 a week from home. Pay $15 for the training kit and start tomorrow. |
| H080 | fraud | novel | medium | Shaqo dibadda ah ayaa kuu diyaar ah. Fiisaha $100 hadda bixi, mushaharku waa $1,500. |
| H081 | fraud | novel | medium | Invest $50 today and receive $150 in three days. Guaranteed, many people have been paid. |
| H082 | fraud | novel | medium | Lacagtaada saddex laab ayaan kuugu celinaynaa 24 saacadood gudahood. Ku bilow $20. |
| H083 | fraud | novel | medium | Your parcel is held at customs. Pay the $4 clearance to DEMO-885 or it will be returned. |
| H084 | fraud | novel | medium | Waxaan hayaa sawirradaada gaarka ah. Haddii aanad $100 soo dirin, qof walba waan u dirayaa. |
| H085 | fraud | novel | medium | Your loan of $400 is approved with no papers. Send the $25 insurance first to receive it. |
| H086 | fraud | novel | medium | Wiilkaagu shil buu galay, waxaan joognaa isbitaalka. $90 soo dir si qalliinka loo bilaabo. |
| H087 | fraud | novel | medium | Agent ayaan ahay, cash ayaan kuu keenayaa. First $70 ku soo dir e-wallet, then waan imanayaa. |
| H088 | fraud | novel | medium | I am a widow with $2 million to donate to charity. Reply so I can move it through your account. |
| H089 | fraud | novel | medium | Barnaamijka gargaarka: qoyskaaga $150 ayaa loo qoondeeyay. Diiwaangelinta waa $5, hadda soo dir. |
| H090 | fraud | novel | medium | Boss here, I am in a meeting. Buy five airtime vouchers of $10 and text me the numbers. |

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
