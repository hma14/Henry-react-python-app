# LottoTry AI Assistant – Phase 2

This version adds read-only historical draw retrieval and descriptive analytics using the real `dbo` schema supplied by the user.

## Database tables mapped
- `BC49`: Number1..Number6 + Bonus
- `Lotto649`: Number1..Number6 + Bonus
- `LottoMax`: Number1..Number7 + Bonus
- `DailyGrand`: Number1..Number5 joined to `DailyGrand_GrandNumber.GrandNumber` on DrawNumber
- `Cash4Life`: Number1..Number5 joined to `Cash4Life_CashBall.CashBall` on DrawNumber
- `NewYorkTake5`: Number1..Number5
- `TexasCashFive`: Number1..Number5

Only these allow-listed table and column names are used to construct SQL identifiers. All request values (limit/offset) are bound parameters. No write endpoint or arbitrary SQL endpoint is exposed.

## Setup
Keep your existing `.env`; importantly, retain the working driver setting:
`DB_DRIVER=ODBC Driver 17 for SQL Server`

```powershell
cd D:\programs\lottotry-ai-assistant\backend
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

## New endpoints
- `GET /api/lotteries/catalog`
- `GET /api/lotteries/{lottery_key}/draws?limit=100&offset=0`
- `GET /api/lotteries/{lottery_key}/analytics?last_n=100`

Supported keys: `bc49`, `lotto649`, `lottomax`, `dailygrand`, `cash4life`, `newyorktake5`, `texascashfive`.

Examples:
- `/api/lotteries/bc49/draws?limit=20`
- `/api/lotteries/lotto649/analytics?last_n=100`
- `/api/lotteries/dailygrand/draws?limit=50`

The analytics endpoint returns observed-number frequencies, bonus frequencies, average odd count, an explicitly labelled descriptive low-number statistic, and consecutive-pair rate. Frequencies are descriptive historical summaries, not predictions of future independent draws.

## Phase 3 — DeepSeek chat

Add `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, and `DEEPSEEK_MODEL` to the existing `backend/.env`. Install the `openai` Python package from `requirements.txt`, restart Uvicorn, then call `POST /api/assistant/chat` or use the React dashboard chat panel. The backend uses the OpenAI-compatible DeepSeek client and exposes only read-only, allow-listed analytics and recent-draw tools. Never expose the API key in frontend code.
