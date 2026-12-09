# Blinky – an AI assistant for Blink

A Hebrew, right-to-left, mobile-first chat assistant for **Blink**, the Israeli app for investing in US stocks and ETFs. It is built for young people at the start of their investing journey and adapts its explanations to the user's level.

Blinky answers three kinds of questions, each from the right source:

| Question | Source | Example |
|---|---|---|
| How to do things in Blink | Blink's help-center summary (`blink_help.md`), then a search limited to heyblink.com, then Blink support | מה ההבדל בין פקודת Market לפקודת Limit בבלינק? |
| Current information | Web search, with exchange times converted to Israel time in code | באיזו שעה לפי שעון ישראל נסגר המסחר הרגיל בנאסד״ק ב־24 בדצמבר 2026? |
| Numbers about a US stock or ETF | Live market data from Yahoo Finance (`yfinance`), with a cache and a recorded backup | איך השתנו המחירים של AAPL ושל MSFT בחודש האחרון? |

Every answer links its sources; prices state the currency and the date of the data. Blinky compares and explains, but never recommends buying or selling, never asks for credentials, and runs without a trading account.

<p>
  <img src="docs/images/welcome.jpg" width="230" alt="Welcome screen">
  <img src="docs/images/help-answer.jpg" width="230" alt="Answer from Blink's help content">
  <img src="docs/images/web-answer.jpg" width="230" alt="Answer from web search">
  <img src="docs/images/market-answer.jpg" width="230" alt="Market data answer with charts">
</p>

## Quick start

Requirements: macOS or Linux, Python 3.12, Node 20+, [uv](https://docs.astral.sh/uv/) (or plain `pip`), an OpenAI API key.

```bash
# 1. Backend
cd backend
uv venv -p 3.12 .venv && uv pip install -p .venv/bin/python -r requirements-dev.txt
cp .env.example .env          # then set OPENAI_API_KEY (and ADMIN_CODE for the dashboard)

# 2. Frontend
cd ../frontend
npm install

# 3. Run both (API on :8000, web app on :5173)
cd ..
./start.sh
```

Open **http://localhost:5173**. For the phone view use Chrome's device toolbar (`⌘⌥I`, then `⌘⇧M`), or install the app from Chrome's address bar ("Install Blinky"). The web app listens on this machine only; to try it on a real phone on the same Wi-Fi, start it with `BLINKY_LAN=1 ./start.sh`.

| URL | What it shows |
|---|---|
| http://localhost:5173 | The chat |
| http://localhost:5173/?dev=1 | The chat plus, under each answer, its source, level, tokens, time and guard result (`?dev=0` turns it off; the **dev** switch in the header does the same, which is how to toggle it in the installed app) |
| http://localhost:5173/admin | Admin dashboard (asks for `ADMIN_CODE`) |

### Configuration (`backend/.env`)

| Setting | Default | Purpose |
|---|---|---|
| `OPENAI_API_KEY` | — | Required. Server-side only, never sent to the browser or committed. |
| `OPENAI_MODEL` | `gpt-5.4-mini` | Assistant model |
| `JUDGE_MODEL` | `gpt-5.4` | LLM judge in the evaluation set |
| `ADMIN_CODE` | — | Access code for `/admin` |
| `ASSISTANT_NAME` | `Blinky` | Name shown in the app and used in the prompt |
| `MARKET_DATA_MODE` | `live` | `snapshot` serves only the recorded market data (offline demo) |
| `BUDGET_USD`, `PRICE_*` | 15, placeholders | Cost estimate on the dashboard; set to your OpenAI price list |

## Architecture

```mermaid
flowchart TB
  UI["React + Vite + TypeScript (installable web app)<br/>Hebrew RTL chat · charts · sources · feedback"]
  S["Scope and level check (small model call)<br/>unrelated → fixed reply · mixed → note · level signal"]
  API["FastAPI · agent loop (OpenAI Responses API)<br/>system prompt = rules + today's date + blink_help.md"]
  G["Runtime guard (code)<br/>advice · credentials · prices · Hebrew · offers"]
  T1["web_search (built in)"]
  T2["search_blink_site<br/>web search limited to heyblink.com"]
  T3["get_market_data<br/>yfinance → cache → snapshot → synthetic"]
  T4["convert_time<br/>IANA time-zone database"]
  DB[("SQLite log<br/>answers · tool calls · feedback")]
  ADM["/admin dashboard"]
  UI -- "POST /api/chat · streamed (SSE)" --> S --> API
  API --> T1 & T2 & T3 & T4
  API --> G --> UI
  API --> DB --> ADM
```

- **Backend** (`backend/`): `app.py` (API), `agent.py` (agent loop and streaming), `scope.py` (scope check and knowledge-level signal), `prompts.py`, `guard.py`, `monitoring.py` (SQLite log), `admin.py` (dashboard metrics), `tools/` (market data, Blink-site search, time zones), `knowledge/blink_help.md`, `data/snapshot/` (recorded prices for 11 tickers).
- **Frontend** (`frontend/`): `src/App.tsx` (chat), `src/components/` (Markdown with right-to-left number handling, charts, sources and feedback), `src/admin/` (dashboard), `e2e/` (Playwright tests).
- **Docs** (`docs/`): README images.

### How one question flows

```mermaid
flowchart LR
  Q["<b>Question</b><br/>Hebrew chat"]
  S["<b>Scope + level check</b><br/>gpt-5.4-mini · no reasoning"]
  A["<b>Agent loop</b><br/>gpt-5.4-mini · up to 5 rounds"]
  G["<b>Runtime guard</b><br/>checks in code"]
  R["<b>Answer</b><br/>streamed · sources · charts"]
  F["<b>Fixed redirect</b>"]
  T["<b>Tools</b><br/>web_search · search_blink_site<br/>get_market_data · convert_time<br/>set_user_level"]
  Q --> S --> A --> G --> R
  S -- unrelated --> F --> R
  A -- call --> T
  T -- result --> A
  G -. regenerate .-> A
  classDef core fill:#e8f0fe,stroke:#2563eb,stroke-width:2px,color:#0b1220
  class A,G core
```

Every step is logged to SQLite and shown on the `/admin` dashboard. The LLM judge (gpt-5.4) is not on this path: it runs only in the offline evaluation.

### Key decisions

- **The help summary sits in the system prompt** (about 10 KB), rather than in a search index. Every answer cites the section's Blink page. Questions it doesn't cover go to a search limited to heyblink.com, then to Blink support. App steps are never invented.
- **Numbers are calculated in code, never by the model.** The market tool returns the change, percentage, high and low ready-made; the time-zone tool converts exchange hours per date (US and Israeli clock changes fall on different dates).
- **Rules are enforced in layers.** The prompt states them; tool descriptions and tool results repeat them; a code guard checks every answer (bare yes/no to a buy question, advice wording, requests for credentials, prices taken from web search, gendered self-reference, trailing offers) and regenerates or patches it.
- **Scope: investing, markets and Blink.** Questions next to them (inflation, interest rates, market holidays) are answered. A small model call checks each question first: clearly unrelated ones (weather, recipes) get a fixed redirect with no web search; mixed ones are answered for the market part only. A prompt rule alone wasn't enough: the model searched the web and reported the weather forecast in 4 of 6 evaluation runs. The check adds about one second and a fraction of a cent per question, and fails open if it errors.
- **Stateless server.** The browser keeps the conversation and knowledge level; the server stores only an anonymous log for monitoring.
- **Market data survives failures:** cache (10 minutes) → live Yahoo → recorded snapshot (clearly labelled) → synthetic data (test symbols only).

## Tests and evaluation

```bash
cd backend && .venv/bin/python -m pytest              # 162 unit tests, no network
cd frontend && npm run test:e2e                       # 37 UI tests, mocked API (chat on a Pixel 7, dashboard on desktop)
cd frontend && npm run test:e2e:live                  # the 3 example questions + dashboard, real model
cd backend && .venv/bin/python -m eval.run_eval       # evaluation set: 24 cases × 2 runs
```

- **Unit tests** cover the agent loop with a scripted model (guard regeneration, tool errors, disconnects), the market tool and its fallbacks, time-zone conversion (including the weeks when only one country is on daylight-saving time), the guards, the dashboard numbers, and the evaluation's own checks. Each test gets its own empty database.
- **UI tests** (Playwright on local Chrome; the chat on Pixel 7 emulation, the dashboard on desktop) cover layout, streaming, charts, right-to-left numbers and times, feedback, level buttons, developer mode, persistence, errors, stalled connections and the dashboard. They save screenshots to `frontend/e2e/screenshots/`. `npm run build` also type-checks them.
- **The evaluation set** runs 24 tricky cases through the real agent. Each answer is graded twice: by code checks (tool used, currency, date, link, Hebrew, no advice, time format) and by a `gpt-5.4` judge with a pass/fail rubric (accuracy against the reference, hidden advice, level, relevance, natural gender-neutral Hebrew). It writes a report to `backend/eval/results/`, and saves what finished if a run is stopped.

On the first 17 cases (2 runs each), prompt versions v4 → v6 raised runs passing every code check from 26/34 to 33/34, and runs passing every judge criterion from 25/34 to 30/34. On the full set of 24 cases with the current prompt (v12), 46/48 runs pass every code check and 38/48 every judge criterion; the judge failures are mostly level and relevance nuances, and all 48 runs pass the code check for advice.

### Maintenance scripts

| Command | When |
|---|---|
| `cd backend && .venv/bin/python scripts/record_snapshot.py` | Before a demo, after the US close: refreshes the recorded market data used when Yahoo is unavailable |
| `cd backend && .venv/bin/python -m eval.make_calibration_set` | After a full evaluation run: rebuilds the answers shown on the dashboard's Calibrate LLM Judge tab |
| `cd backend && .venv/bin/python -m eval.rejudge_calibration` | After changing the judge rubric: re-grades the answers you disagreed on (about one judge call each) |
| `cd frontend && uv run --no-project --with pillow python scripts/make_icon.py` | To regenerate the app icons (`--preview` also saves a strip of all sizes) |

## Monitoring

Every answer is logged with its source (help file, Blink-site search, web search, market data, general knowledge, support referral, out of scope), tools, tokens, latency, guard result, knowledge level, prompt version and 👍/👎 feedback with a reason. The **admin dashboard** at `/admin` has four tabs: three form one improvement loop, and Trace shows how a single answer was produced.

| Tab | Question it answers | Contents |
|---|---|---|
| **Overview** | What's happening? | Usage, response time, errors, guard rate, help-file coverage, 👎 rate, open findings, budget burn with a projected run-out date, answer sources, market-data sources and cache hit ratio, most-asked and unsupported tickers, tool latency |
| **Findings** | What needs fixing? | Every 👎, help-file gap, failed answer and tool error gets a decision (open, fixed, content team, not a bug, test traffic) and a note; **Add to evaluation set** turns a finding into a permanent test case (`backend/eval/added_cases.json`) |
| **Calibrate LLM Judge** | Did the fixes work, and can the judge be trusted? | Latest evaluation results per case, the cases added from Findings, and **judge calibration**: a human agrees or disagrees with the LLM judge's verdicts on saved answers, giving an agreement rate. A disagreement is applied by fixing the rubric in `backend/eval/judge.py` (bumping `JUDGE_VERSION`) or the case's expected answer, then `python -m eval.rejudge_calibration` re-grades only the disagreed answers; each shows resolved, still differs or open |
| **Trace** | How was this answer produced? | One answer step by step, as a timeline: the scope check, each model round, each tool call and its result, the guard's decisions, any regenerated draft, with timing and tokens per step. Opened from a finding (**View trace**), from the latest answers, or from the **trace** link under each answer in developer mode. Stored in the `trace_steps` table, keyed by the answer id |

Evaluation and test traffic is hidden by default. Example of the loop: the model guessed the ticker `SNP` for the S&P 500; the tool error showed up in Findings, became the `sp500_index` evaluation case, and a prompt rule (indices aren't tickers: use SPY or VOO) made it pass. Likewise, the phone-number question showed up as a help-file gap and was added to the help summary.

<img src="docs/images/admin-dashboard.jpg" width="700" alt="Admin dashboard">

## Cloud deployment

The app deploys as one Vercel project: the Vite build is served as static files and the FastAPI backend runs as a Python serverless function under `/api`, with the same code as locally. Secrets (`OPENAI_API_KEY`, `ADMIN_CODE`) move to Vercel's encrypted environment variables. Vercel's functions don't keep files, so the SQLite log moves to a managed Postgres (Supabase or Neon, same tables), LLM traces to Langfuse or MLflow, and the recorded market snapshot to object storage refreshed by a scheduled job after the US close. Because the URL is public, the chat needs per-device rate limiting and a spend cap on the OpenAI key, and the admin page an identity provider rather than a shared code. Yahoo Finance often rate-limits cloud servers, so production should use a licensed market-data provider (e.g. Alpaca or Polygon) behind the same tool interface, with the snapshot as the fallback. Inside the Blink app itself, the assistant would receive the logged-in user's token, enabling per-user knowledge levels and history with consent and a "reset what you know about me" control.

## Limitations

- Live market data comes from `yfinance`, an unofficial Yahoo Finance library: fine for a demo, not licensed for production.
- Only US-listed stocks and ETFs are supported, as the brief asks.
- The help content is a dated summary (6 Dec 2026); a production version would sync Blink's help center regularly.
- Rules are enforced by prompt, tools and code checks; the evaluation shows a few remaining borderline cases (see `backend/eval/results/latest.md` after a run).
