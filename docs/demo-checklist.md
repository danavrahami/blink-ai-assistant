# Demo checklist

## The night before

1. After the US market closes (about 23:00 Israel time), refresh the backup market data:
   ```bash
   cd backend && .venv/bin/python scripts/record_snapshot.py
   ```
2. Run the tests:
   ```bash
   cd backend && .venv/bin/python -m pytest
   cd frontend && npm run test:e2e
   ```
3. Optional, a few cents: run the three example questions against the real model:
   ```bash
   cd frontend && npm run test:e2e:live
   ```

## Before the meeting

1. `./start.sh` from the project root.
2. Open the installed Blinky app (or http://localhost:5173 in Chrome's mobile view).
3. Ask one question to warm up the cache and confirm the OpenAI key works.
4. For the technical part, turn on the **dev** switch in the header (or open http://localhost:5173/?dev=1) to show each answer's source, tokens and timing.

## If something breaks

| Symptom | What to do |
|---|---|
| Market answers fail or Yahoo is slow | Set `MARKET_DATA_MODE=snapshot` in `backend/.env` and restart. Answers use the recorded data and say so. |
| "אין חיבור לשרת" in the chat | The backend isn't running: restart `./start.sh`. |
| General error message in the chat | Check the terminal running the backend; usually an expired OpenAI key or no internet. |
| Web search answers are slow | Normal: 5–10 seconds. Show the Blink-help question meanwhile (about 3 seconds). |
| No internet at all | Market questions still work in snapshot mode; help and search questions need the OpenAI API. |
