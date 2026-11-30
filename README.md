# A-Stock Trading

[English](README.md) | [简体中文](README.zh-CN.md)

[![Python](https://img.shields.io/badge/Python-3.10%2B-blue.svg)](https://www.python.org/)
[![React](https://img.shields.io/badge/React-18%2B-61DAFB.svg)](https://react.dev/)
![License](https://img.shields.io/badge/License-Non--Commercial-red.svg)

An AI-powered, multi-agent research and trading-assistance system built for the
China A-share market. It combines public market data, quantitative screening,
portfolio context, and LLM debate to produce practical account-level action
plans.

> [!WARNING]
> This project is for research and personal learning only. Its output is not
> investment advice. Market data may be delayed or unavailable, and all trading
> decisions and risks remain with the user. Do not expose the application
> directly to the public internet without adding authentication and rate limits.

## Product Preview

![Four Lights strategy with A-share red signals](docs/images/four-lights-strategy.png)

## Highlights

- **Multi-agent structured debate** — Chan Theory structure, technical, capital-flow, fundamental, sentiment, industry, bullish, and bearish agents analyze role-tailored evidence and engage in structured cross-examination before an operator produces the final report (`NO TRADE` / defensive cash stance is explicitly supported during weak market regimes).
- **Chan Theory multi-timeframe resonance (`chan_engine.py` & `chan_strategy.py`)** — deterministic K-line inclusion merging, fractals, strict `Bi` strokes, `Zhongshu` `[ZD, ZG]` detection, MACD area divergence, and Daily + 30m `1B/2B/3B` signal scoring with interactive K-line chart overlays.
- **A-share market regime engine (`market_regime.py`)** — tracks major index MA20 positioning, liquid breadth, limit-up/limit-down/broken-limit rates, max consecutive boards, and leading sectors to classify market cycles (`ice_point`, `recovery`, `bull_rush`, `divergence`, `ebb_tide`).
- **Four quantitative stock-selection workflows** — Chan multi-timeframe resonance (`3–10 days`), Four Lights (`1–5 days`), early-limit-up strong-stock scanner (`1–3 days`), and late-session overnight strategy (`overnight`), all backed by signal history tracking and an A-share `T+1` / 100-share-lot historical backtest engine (`backtest_engine.py`).
- **Portfolio intelligence & T+1 ledger** — tracks cash, risk limits, trading style, cost, `T+1` available quantity (with automatic next-session unlock and buy/sell trade accounting), targets, stops, and one-click whole-portfolio action plans.
- **Resilient A-share data pipeline** — forward-adjusted (`fqt=1`) Eastmoney K-lines, Tencent/Sina/Eastmoney multi-source realtime quotes, Eastmoney intraday trends (`trends2`), Wilder RSI & ATR14, capital flow, fundamentals, industry comparison, news, and community sentiment.
- **Browser-local AI key privacy (BYOK)** — AI provider, model, and API keys are stored locally in browser `localStorage` and forwarded in-memory per request without writing keys to the server database (with server-side key masking).
- **Multiple LLM providers & Feishu integration** — OpenAI, DeepSeek, Qwen, Gemini, SiliconFlow, and Grok-compatible configuration, plus Feishu bot command triggers.

## TradingAgents-Inspired Research Team

This project draws inspiration from the collaborative research pattern of
[TradingAgents](https://github.com/TauricResearch/TradingAgents) and adapts it
to public A-share data, China-market indicators, local portfolio constraints,
and a browser-based workflow. It is not a drop-in copy of the upstream project;
the data adapters, prompts, task persistence, strategy scanners, portfolio
model, and user interface are implemented for this repository.

Instead of asking one model to make every judgment, the system simulates a
small investment-research desk:

- **Technical analyst** — K-line structure, moving averages, MACD, RSI, KDJ,
  BOLL, volume, and key price levels.
- **Capital-flow analyst** — main, super-large, large, medium, and small-order
  flows, including short-term persistence.
- **Fundamental analyst** — valuation, profitability, growth, and financial
  quality.
- **Sentiment analyst** — news, announcements, community discussion, and event
  risks.
- **Industry analyst** — peer ranking, sector strength, relative performance,
  and leader linkage.
- **Bull and bear researchers** — deliberately challenge the consensus from
  opposite directions.
- **Intraday and review agents** — focus on T-trading opportunities and test
  whether the original thesis still holds.
- **Operator / portfolio manager** — resolves disagreements and converts
  research into the final action plan.

![Configurable specialist agents](image/agents.png)

The decision process has three stages:

1. **Independent analysis** — selected specialists receive the same market and
   account evidence and analyze it from their own mandates.
2. **Cross-agent debate** — agents inspect other opinions, challenge weak
   assumptions, and revise their conclusions over configurable rounds.
3. **Final decision** — the operator identifies consensus and conflicts, checks
   account constraints, and produces a structured Markdown report.

Single-stock and multi-stock tasks support quick, balanced, and deep modes. In
multi-stock mode, candidates are evaluated under a shared context, and the
operator may select a primary candidate, a backup candidate, or `NO TRADE`.

## Four Lights Strategy

The strategy scans liquid A-shares, preselects up to 30 candidates, and ranks
them by four independent signals. A stock is marked actionable when at least
three lights are on. The intended holding horizon is **1–5 trading days**.

### Trend light

The trend light turns on only when all of the following are true:

- current price is above MA5;
- `MA5 > MA10 > MA20`, forming a strict bullish moving-average alignment;
- MACD DIF is greater than or equal to MACD DEA.

This is deliberately strict. A strong rebound can pass momentum and volume
checks while the trend light remains off until MA10 rises above MA20. For
example, a candidate with `MA5 > MA20 > MA10` is improving, but has not yet
formed a fully confirmed bullish alignment.

### Momentum light

- RSI(14) is between 50 and 75;
- five-session return is above 0% and no more than 18%;
- current-session change is between -1.5% and 6%.

### Volume light

- turnover amount is at least CNY 300 million;
- turnover rate is between 2% and 15%;
- projected volume ratio is between 1.1 and 3.5.

### Capital light

- preferred rule: five-session main capital flow is positive with at least
  three positive sessions;
- fallback rule: when five-session history is unavailable, today's main inflow
  must be positive and its ratio must be at least 3%.

Capital-flow retrieval uses three layers: Eastmoney history first, optional
Tushare history when `TUSHARE_TOKEN` is configured, and local daily snapshots as
a long-term fallback. Local data is labeled as five-session data only after five
distinct trading sessions have been accumulated.

## Portfolio-Level Analysis

The **Analyze Entire Portfolio** action uses the default five complementary
agents and provides:

- market-regime and breadth assessment;
- total assets, cash, exposure, capacity, and concentration checks;
- per-holding trend, profit/loss, available quantity, and thesis review;
- prioritized actions with quantity or percentage adjustments;
- entry/exit triggers, stop-loss, take-profit, validity period, and T-trading
  plan;
- a cash and total-position plan consistent with the configured risk limits.

Held stocks are automatically synchronized to the watchlist.

## How It Works

1. Collect market, technical, capital-flow, fundamental, and sentiment data.
2. Inject trading profile and live portfolio context into every relevant prompt.
3. Run selected agents in parallel for independent analysis.
4. Let agents challenge or refine other opinions during debate rounds.
5. Use an operator model to reconcile evidence, constraints, and disagreements.
6. Persist steps and the final Markdown report for polling and export.

## Interface Gallery

### Market data and interactive K-line analysis

![Stock detail, real-time quote, K-line, and technical indicators](image/information1.png)

### Parallel specialist reasoning

![Multiple agents analyzing the same evidence](image/chat1.png)

### Structured final research report

![Operator-generated Markdown research report](image/result1.png)

## Project Structure

```text
.
├── api_server.py                  # Flask entry point
├── api_routes.py                  # Market, Chan, strategy, backtest, and AI task APIs
├── portfolio_routes.py            # Trading profile, buy/sell, and position APIs
├── chan_engine.py                 # Chan Theory fractals, Bi, Zhongshu, and MACD divergence
├── chan_strategy.py               # Multi-timeframe Chan resonance scanner
├── market_regime.py               # A-share market cycle, breadth, and limit-up ecosystem
├── backtest_engine.py             # T+1 & lot-size historical backtest engine
├── four_lights_strategy.py        # Four Lights market-wide scanner
├── overnight_strategy.py          # Late-session overnight strategy
├── strategy_scorer.py             # Strong-stock quantitative ranking
├── strategy_signal_service.py     # Signal persistence and validation
├── market_context_service.py      # Market sentiment snapshot
├── pipeline_feishu.py             # Feishu-triggered strategy pipeline
├── data_fetchers.py               # Tencent/Eastmoney/Sina resilient market-data adapters
├── technical_indicators.py        # Wilder RSI, ATR14, MACD, MA, and realtime bar alignment
├── models.py                      # SQLite models and migrations
├── docs/
│   └── feishu_setup.md
└── stock_frontend/                # React + TypeScript + Vite frontend (supports VITE_BASE_PATH)
```

## Quick Start

### 1. Backend

```bash
git clone https://github.com/DLWangSan/a-stock-trading.git
cd a-stock-trading

pip install -r requirements.txt
python api_server.py
```

The backend runs at `http://localhost:5010` by default. Set `PORT` to override
the port.

### 2. Frontend

```bash
cd stock_frontend
npm install
npm run dev
```

The Vite development server runs at `http://localhost:5173`.

### 3. AI Configuration (Local-First BYOK)

Open **Settings** in the web application and configure your provider, API key,
and model. By default, API keys and model preferences are stored **only in your
browser's `localStorage`** and forwarded in-memory per request—never persisted
to the server SQLite database. Enable at least two agents before starting a
debate (five complementary core agents are selected by default).

### 4. Subdirectory Frontend Build (Optional)

To serve the frontend under a subpath such as `/web/` behind Nginx:

```bash
cd stock_frontend
VITE_BASE_PATH=/web/ npm run build
```

Optional environment variable:

```env
TUSHARE_TOKEN=your_tushare_token
```

The application works without this token. It only adds a secondary historical
capital-flow source when the account has permission for Tushare's `moneyflow`
API.

## Feishu Command Pipeline

The backend supports a single command-triggered workflow:

1. execute a stock-selection strategy;
2. collect all selected stocks and market data;
3. run a multi-stock agent debate;
4. persist every analysis/debate step and final report;
5. optionally send status or result notifications to Feishu.

Main endpoints:

- `POST /api/pipeline/strategy_to_multi_debate`
- `POST /api/feishu/events`
- `GET /api/ai/debate/status/<job_id>`

See the complete setup guide in
[docs/feishu_setup.md](docs/feishu_setup.md).

## Key APIs

- `GET /api/market/regime` — A-share market cycle, breadth, and limit-up/down stats
- `GET /api/chan/<code>` — multi-timeframe Chan Theory structures & chart overlays
- `POST /api/strategy/chan/scan` — execute a Chan multi-timeframe resonance scan
- `GET /api/strategy/chan/history` — Chan signal history and validation
- `POST /api/strategy/backtest` — historical `T+1` backtest for `chan` / `four_lights`
- `GET /api/strategy/strong_stocks` — ranked strong-stock candidates
- `POST /api/strategy/four_lights/scan` — execute a Four Lights scan
- `GET /api/strategy/four_lights/history` — signal history and validation
- `POST /api/strategy/overnight/scan` — execute an overnight ultra-short scan
- `GET /api/portfolio` — account and portfolio snapshot (with auto `T+1` unlock)
- `POST /api/portfolio/buy` / `POST /api/portfolio/positions/<id>/sell` — `T+1` & lot-enforced trades
- `POST /api/portfolio/analyze` — one-click account-level analysis
- `POST /api/ai/debate/start/<code>` — single-stock debate
- `POST /api/ai/debate/start_multi` — multi-stock comparative debate
- `GET /api/ai/debate/status/<job_id>` — task progress, steps, and report

## Data Reliability

The project intentionally relies mainly on public internet endpoints, so an
upstream provider may throttle, change, or temporarily block requests. Critical
paths use timeouts, retries, caching, fallback sources, and explicit
data-completeness labels. For production-grade use, connect a licensed market
data provider and add authentication, observability, and scheduled backups.

## Development Checks

```bash
# Python syntax check
python -m compileall -q .

# Frontend production build
cd stock_frontend
npm run build
```

## License and Disclaimer

- Personal study, technical research, and non-profit sharing are allowed.
- Commercial resale, paid repackaging, and profit-oriented redistribution are
  prohibited.
- Data copyrights remain with their original providers.
- The maintainers accept no responsibility for trading losses or data errors.

If this project helps you, consider giving it a star.
