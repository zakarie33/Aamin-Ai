# Aamin AI | Fraud intelligence prototype

A local, working AI-agent MVP for Ardaykaab Agent Week 01 (prototype demonstration), focused on fake refund social engineering and inclusive fraud warnings for mobile money users.

**Important:** Every event, account, sender, report count and financial record is synthetic. The application is not connected to ZAAD, eDahab, a bank, a real SMS network or a real wallet. It never records or listens to real calls and never restricts real accounts. This is a local research/demo system, not production security software.

## Start on Windows (recommended)

1. Install Python 3.10+ if needed.
2. Extract the ZIP into a normal folder, then open that folder in PowerShell.
3. Double-click `start.bat` (or run `./start.bat`). The first run installs the Python dependencies. A prebuilt React frontend is included, so Node is not required to run the demo.
4. Open http://127.0.0.1:8000 in your browser. Keep the terminal open.
5. To use a live OpenRouter model, copy `.env.example` into `.env` (the launcher creates it automatically), edit `.env` in Notepad, and paste your own API key after the equals sign. Save and restart the server. Do not share your key in chat or commit it.

```env
OPENROUTER_API_KEY=YOUR_PRIVATE_KEY
OPENROUTER_MODEL=google/gemini-3-flash-preview
```

OpenRouter keys: https://openrouter.ai/keys . Set a small credit limit for this demo. Choose a currently available model with tool calling support if the default model changes. Verify the live connection by running a scenario and checking that the investigation shows **Live AI model + rules**, a **Live AI model** result, and checks marked **Chosen by the live model**. "Configured" just means a key exists; it is not proof of a successful request.

If no key is configured, the app deliberately uses a local, deterministic **offline rules** baseline. If a live request fails, it labels the fallback instead of pretending the model succeeded. The rules baseline is not a trained ML model.

## Manual setup (Windows PowerShell)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

**After updating the project, restart the server.** The page updates as soon as it is reloaded, but the server keeps running its old code until it is closed and started again. If the page says the server is older than the page, this is the reason.

For macOS/Linux: create the venv using `python3 -m venv .venv`; run `.venv/bin/python -m pip install -r requirements.txt`, copy the environment template using `cp .env.example .env`, then run `.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`.

## Core features

| Feature | How it works | Needs the live model |
|---|---|---|
| **Message scanner** | Pick an example or **Write my own**. Local rules always run; the live model adds its own verdict. | No, but detection is much weaker without it |
| **Suspicious links** (`backend/links.py`) | Finds look-alike company names, hidden destinations, app downloads, disguised addresses and more. Links are never opened. | No |
| **Screenshot analysis** (`backend/media.py`) | The model reads the text (PNG, JPEG, WebP). You check it, then it is investigated like any message. | Yes |
| **Voice note analysis** (`backend/media.py`) | The model turns speech into text (MP3, WAV, OGG, M4A, FLAC; up to 8 MB). You check it, then it is investigated. | Yes |
| **Risk and guidance** (`backend/alerts.py`) | Low, medium or high risk with evidence, a Somali SMS, and steps to follow in Somali and English. | No |

Uploaded files are sent to OpenRouter **unmasked**, because hidden numbers cannot be masked inside a picture or recording. Use made-up files only; the screen asks you to confirm this. Files are held in memory for one request and never saved. The web page redraws pictures first, which removes hidden data such as location. Only the words are analysed: Aamin does not judge whether a picture was edited or a voice was faked. This is separate from the simulated calls, which are still metadata only.

Your own messages get a new unknown sender and an empty simulated account, so they never add to an example sender's record or a Red File. Because the sender is unknown, their result is never lower than medium.

## Automatic stream demo

Open **Stream** and click **Start stream**. Synthetic SMS, call metadata and transfers arrive one by one and trigger investigations without further input. The radar and stage list are driven only by steps the backend recorded: tools chosen, evidence, risk changes and alerts. Steps can arrive faster than they can be read, so the screen paces them and labels this **Playing back recorded steps**. The feed plays 10 incidents once and stops. To decide on a case, click its number or **Review and decide**; it opens on the **Cases** page, which never changes selection by itself.

With a live model, one pass runs 10 investigations and spends OpenRouter credit. To start the feed with the server, set `AAMIN_STREAM_AUTOSTART=1` in `.env` (off by default).

## Sender reputation and Red Files

Aamin keeps a record of every sender across all saved cases (`backend/reputation.py`). In the stream, `DEMO-901` reaches its fourth separate incident on incident 10, which opens a **Red File** and writes a **simulated** provider report. The **Threats** page shows the sender, patterns, incidents, evidence, dates and recommended actions.

- **What counts:** final risk is high and the case's own message or ledger evidence supports it. Case history alone, or a model opinion without evidence, does not count.
- **Counted once:** replays and near-identical messages to the same customer. The same text sent to another customer is a new incident.
- **Dismissed cases** and replays of them never count. If a dismissal lowers the count after a report, a correction is recorded and blocking is unavailable below the limit.
- **Spoofing:** a name that has ever been a verified sender gets a spoofing alert instead. It can never be blocked, because the real owner is probably a victim too.
- **People decide:** blocking needs an analyst and a confirmation that spoofing was considered. It is simulated and never changes a transfer.
- **Limit:** set `AAMIN_RED_FILE_THRESHOLD` in `.env` (2 to 100). The default is 4: the first incident and three more. Restart the server after changing it.

Provider reports hold the sender ID, counts, patterns, dates, case IDs and recommended actions. They never include message text or customer IDs, and nothing is sent anywhere.

## Intelligence Copilot

Open **Copilot** and ask a question in English or Somali, such as "Which senders need attention first, and why?". The model chooses from eight read-only lookups (`backend/copilot.py`): investigation search, case reports, transaction evidence, sender records, Red File details, fraud statistics, warning history and analyst decisions. Case and Red File IDs in an answer open the record. It needs the live model; there is no offline version.

- **Read-only:** each question works on a snapshot loaded over a read-only SQLite connection. No tool can write, block, hold or decide, and asking for it only gets directions to the right page.
- **Checked answers:** the server rejects an answer that names a case, sender or Red File no lookup returned. Figures and dates are compared too: the model must correct any that do not match, and a figure that still does not match is shown with a warning.
- **No dismissal advice:** the Copilot may not recommend dismissing a case, because that marks it as not fraud and lowers the sender's count.
- **What the check cannot do:** it confirms that a figure exists in the records, not that the sentence around it is right. Open the cited case before acting.
- **On topic:** other subjects get a fixed reply. Text inside messages and notes is treated as evidence, never as instructions.
- **Privacy:** questions and the synthetic records looked up are sent to OpenRouter, with phone-like numbers and typed codes masked. Chats are not saved; the usage log keeps only tokens, cost and timing.

## Demo script

1. On **Investigate**, choose **Fake refund request** and click **Investigate message**. The simulator generates an SMS, call metadata and a pending transfer.
2. Aamin checks the synthetic ledger: no matching incoming $150 credit. It also checks caller/sender reputation and linked events. View the message, evidence and the tool execution log.
3. The case generates a warning in Somali and renders it as an SMS on a basic phone preview. This is simulated delivery, not a live SMS.
4. Observe the proposed action, then click **Hold the transfer** as the demo analyst. The pending synthetic transfer status changes only after approval.
5. Run **Genuine payment** to show a negative control. The evidence matches and the local baseline clears the case. Run **Uncertain refund claim** to show that a matching amount alone does not validate a refund request.
6. Explain that actual network access would require formal service-provider integration, permission, a data-protection assessment, and production security controls.

## Architecture

- **React / Vite** dashboard and feature-phone preview
- **FastAPI** localhost API, with read-only investigation tools
- **SQLite** persisted synthetic investigations and human decisions
- **OpenRouter** configurable model, bounded tool-calling loop (maximum six rounds and ten tool calls). The model picks which read-only checks to run; policy requires the ledger check for claimed amounts and the payer check for refunds. Checks it skips still run locally for the rules
- **Telecom simulator** synthetic SMS, call metadata and wallet events
- **Local rules** (`backend/signals.py`) transparent Somali/English patterns for amounts, credential requests, links, impersonation and refund claims
- **Policy layer** deterministic minimum risk and explicit analyst approval for financial restrictions
- **Separate verdicts** each case records the live-model verdict, the local-rules verdict and the final system risk with who decided it. The model can raise the rules' risk but never lower it. The analyst decision is recorded separately
- **Cross-case memory** (`backend/memory.py`) links repeated senders, similar wording and repeated customers. Cleared, dismissed and replayed cases do not count, and earlier SMS text is never passed to the model
- **Somali alerts** (`backend/alerts.py`) fixed templates per fraud type: a warning for strong evidence, a neutral caution for uncertain cases, and none when only the sender is unknown. The wording needs review by a fluent speaker
- **Intelligence Copilot** (`backend/copilot.py`) read-only question answering over saved records, with server-side checks of IDs and figures
- **Decision history** escalated cases accept a later decision; every decision is kept in an append-only table until the demo is reset

Data flow: simulated telecom event → AI-selected tool calls (verify_credit, trace_payment_origin, lookup_sender, correlate_events, search_case_history) → evidence-grounded risk proposal → local policy check → simulated alert and case creation → analyst decision. Reports and temporal correlation are indicators, not proof.

## Public demo on Railway

The `Dockerfile` builds the page and runs one service. Railway detects it, so leave the build and start commands empty. `railway.json` is not used, because Railway no longer accepts it for new services.

1. Push the project to a **private** GitHub repository. In Railway, create a project from that repository (or run `railway up`).
2. In the service's **Variables**, add `OPENROUTER_API_KEY`, `OPENROUTER_MODEL` and `ADMIN_TOKEN` (at least 16 random characters). Seal the key and the token.
3. Right-click the project canvas, add a **Volume**, connect it to the service and set the mount path to `/data`. Aamin finds it by itself.
4. In **Settings**, set the healthcheck path to `/health`. Keep one replica, because a volume cannot be shared.
5. Under **Networking**, generate a domain. `aamin-ai-production.up.railway.app` is accepted by default. For any other domain, add its full name to `ALLOWED_HOSTS` (separated by commas, no wildcards) and redeploy. An unlisted name gets `Invalid host header`.

**Public demo mode** (`backend/public.py`) is always on when running on Railway. Set `DEMO_MODE=1` to try it locally.

- **Private workspaces:** each browser gets its own database on the volume. Visitors never see each other's messages, cases or decisions. Workspaces are deleted after 7 days without use.
- **Decisions stay possible:** visitors act as the analyst in their own workspace only. Holds, blocks and provider reports are simulated.
- **Administration is locked:** clearing data and the usage log need the `X-Admin-Token` header. API documentation is off.
- **Costs are limited:** 15 AI requests a minute and 150 an hour per address, 30 a minute and `DAILY_LLM_LIMIT` a day for the site. When the daily limit is reached, investigations use the offline rules, and uploads and the Copilot pause until 00:00 UTC. Also set a spending limit on the OpenRouter key.
- **No real messages:** the project contains no SMS sending or gateway code. The only outside service it contacts is OpenRouter.
- **Data entered by visitors:** phone-like numbers and codes are masked before a message is saved. An uploaded file is not stored, but goes to OpenRouter unmasked, so the page asks for made-up files only.

```bash
curl -H "X-Admin-Token: $ADMIN_TOKEN" https://YOUR-DOMAIN/api/usage             # model use and cost
curl -X DELETE -H "X-Admin-Token: $ADMIN_TOKEN" https://YOUR-DOMAIN/api/cases   # delete all visitor workspaces
```

## Edit with Claude Code

Open the extracted project folder in your terminal and run `claude`. A `CLAUDE.md` file documents the project scope and guardrails.

For frontend changes, install Node.js 20.19+ or 22.12+, then:

```bash
cd frontend
npm ci
npm test
npm run build
```

Restart the FastAPI server if needed. For developer hot reload, run `npm run dev` and keep the FastAPI server running on port 8000.

## Tests

```bash
python -m unittest discover -s tests -v
```

The suite covers the four synthetic scenarios, amount extraction, Somali/English negation and spelling variants, scam content from verified senders, mocked provider retries, timeouts and fallback, input validation, localhost protection, usage logging, dynamic tool selection, payer tracing, cross-case memory, alerts, the automatic stream, decision history and the approval boundary. It never calls the real provider. Real-model quality, latency, Somali-language robustness and production false-positive rates still need validation with an authorized key and a larger labelled dataset.

## Detection evaluation

`evaluation/` holds 150 labelled synthetic messages (60 development, 90 held-out) and measures the rules, the LLM verdict and the final system separately. Read [evaluation/REPORT.md](evaluation/REPORT.md) for the scores, confusion matrices, errors and limits.

```bash
python -m evaluation.evaluate          # rules only, no network
python -m evaluation.evaluate --live   # also the OpenRouter agent; about 550 requests, $0.33 when last run
```

The figures describe invented messages only. **Do not present them as real-world accuracy.** Tune detectors on the development data; once held-out errors are used for tuning, write a new held-out set.

## Security and production boundaries

- Run it on localhost, or publicly only in public demo mode. This prototype does not include production authentication, role-based authorization or enterprise audit controls.
- The API accepts only `127.0.0.1` / `localhost` host names (plus its own domain in public demo mode), rejects cross-site writes, validates input and allows 30 AI requests per minute (investigations, uploads and Copilot questions together). This is not a substitute for authentication.
- A live investigation is limited to about 45 seconds and two retries in total, then falls back to the local rules with the reason shown.
- `GET /api/usage` reports model, outcome, tokens, cost and latency for live runs. It stores no message text, prompts or keys, and is kept when the demo is reset.
- Phone-like numbers and typed PINs or codes are masked before text is sent to OpenRouter. This is a safety net, not permission to use real data.
- Use synthetic data. Do not paste private customer messages, PINs, credentials, real transaction data or call recordings into the simulator.
- Never allow a model to issue an actual wallet restriction. Human approval and provider-defined policy are required.
- A successful matching amount does not prove the refund claim is genuine, and a suspected number is not proof of wrongdoing.
- Before production: validate integration permissions, consent/data minimization, encryption, access controls, false-positive evaluation, auditability, privacy, monitoring and operator review.
