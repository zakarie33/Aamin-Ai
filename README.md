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

OpenRouter keys: https://openrouter.ai/keys . Set a small credit limit for this demo. Choose a currently available model with tool calling support if the default model changes. Verify the live connection by running a scenario and checking that the completed case shows **OpenRouter agent** and shows the tools chosen by the agent. "Configured" just means a key exists; it is not proof of a successful request.

If no key is configured, the app deliberately uses a local, deterministic **offline rules** baseline. If a live request fails, it labels the fallback instead of pretending the model succeeded. The rules baseline is not a trained ML model.

## Manual setup (Windows PowerShell)

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
Copy-Item .env.example .env
notepad .env
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

For macOS/Linux: create the venv using `python3 -m venv .venv`; run `.venv/bin/python -m pip install -r requirements.txt`, copy the environment template using `cp .env.example .env`, then run `.venv/bin/python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000`.

## Automatic stream demo

Click **Start stream** on the Overview page. Synthetic SMS, call metadata and transfers arrive one by one and trigger investigations without further input. The **Live investigation** panel shows the real steps as they are recorded: tools chosen, evidence, risk changes, alerts and analyst decisions. The feed plays 8 incidents once and stops. While the screen follows the stream, decisions are locked so a case cannot change under the analyst's cursor; click **Pause following** to decide.

With a live model, one pass runs 8 investigations and spends OpenRouter credit. To start the feed with the server, set `AAMIN_STREAM_AUTOSTART=1` in `.env` (off by default).

## Demo script

1. In Overview, choose **Fake refund request** and run the investigation. The simulator generates an SMS, call metadata and a pending transfer.
2. Aamin checks the synthetic ledger: no matching incoming $150 credit. It also checks caller/sender reputation and linked events. View the message, evidence and the tool execution log.
3. The case generates a warning in Somali and renders it as an SMS on a basic phone preview. This is simulated delivery, not a live SMS.
4. Observe the proposed action, then click **Simulate hold** as the demo analyst. The pending synthetic transfer status changes only after approval.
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
- **Decision history** escalated cases accept a later decision; every decision is kept in an append-only table until the demo is reset

Data flow: simulated telecom event → AI-selected tool calls (verify_credit, trace_payment_origin, lookup_sender, correlate_events, search_case_history) → evidence-grounded risk proposal → local policy check → simulated alert and case creation → analyst decision. Reports and temporal correlation are indicators, not proof.

## Edit with Claude Code

Open the extracted project folder in your terminal and run `claude`. A `CLAUDE.md` file documents the project scope and guardrails.

For frontend changes, install Node.js 20.19+ or 22.12+, then:

```bash
cd frontend
npm ci
npm run build
```

Restart the FastAPI server if needed. For developer hot reload, run `npm run dev` and keep the FastAPI server running on port 8000.

## Tests

```bash
python -m unittest discover -s tests -v
```

The suite covers the four synthetic scenarios, amount extraction, Somali/English negation and spelling variants, scam content from verified senders, mocked provider retries, timeouts and fallback, input validation, localhost protection, usage logging, dynamic tool selection, payer tracing, cross-case memory, alerts, the automatic stream, decision history and the approval boundary. It never calls the real provider. Real-model quality, latency, Somali-language robustness and production false-positive rates still need validation with an authorized key and a larger labelled dataset.

## Security and production boundaries

- Run on localhost only. This prototype does not include production authentication, role-based authorization or enterprise audit controls.
- The API accepts only `127.0.0.1` / `localhost` host names, rejects cross-site writes, validates input and allows 30 investigations per minute. This is not a substitute for authentication.
- A live investigation is limited to about 45 seconds and two retries in total, then falls back to the local rules with the reason shown.
- `GET /api/usage` reports model, outcome, tokens, cost and latency for live runs. It stores no message text, prompts or keys, and is kept when the demo is reset.
- Phone-like numbers and typed PINs or codes are masked before text is sent to OpenRouter. This is a safety net, not permission to use real data.
- Use synthetic data. Do not paste private customer messages, PINs, credentials, real transaction data or call recordings into the simulator.
- Never allow a model to issue an actual wallet restriction. Human approval and provider-defined policy are required.
- A successful matching amount does not prove the refund claim is genuine, and a suspected number is not proof of wrongdoing.
- Before production: validate integration permissions, consent/data minimization, encryption, access controls, false-positive evaluation, auditability, privacy, monitoring and operator review.
