# polymarket_btc5m

A lightweight BTC 5-minute manual trading assistant for Polymarket.

It combines:
- a Python analyzer for the current 5-minute BTC window
- a local web dashboard with chart, signal, and history
- a CLI entrypoint for terminal / cron usage

## What is included

This repo contains both frontend and backend:

- `poly_dashboard/index.html` — dashboard HTML
- `poly_dashboard/style.css` — dashboard styles
- `poly_dashboard/app.js` — frontend polling + chart rendering
- `poly_dashboard/app.py` — local HTTP server / backend API
- `poly_analyzer.py` — signal engine and historical result cache logic
- `btc_poly_5m.py` — CLI entrypoint

## Current footprint

Approximate source size at time of packaging:
- `poly_dashboard/`: ~52 KB
- `poly_analyzer.py`: ~20 KB
- `btc_poly_5m.py`: ~4 KB
- whole repo source (without virtualenv): ~148 KB

## What the tool does

Goal:
- judge whether the **current 5-minute window close** is likely to finish above or below the **same window open**
- support **manual** decision-making on Polymarket
- not place trades automatically

Core inputs:
- Binance Spot BTCUSDT price
- 1m / 5m klines
- aggTrades
- order book depth

Displayed outputs:
- locked 5-minute direction
- live score
- current price vs base/open anchor price
- local reconstructed Poly-style chart
- recent result history (up to 30 windows)

## Data source

Primary source:
- Binance Spot BTCUSDT REST API

Current endpoints used:
- `/api/v3/ticker/price`
- `/api/v3/klines`
- `/api/v3/aggTrades`
- `/api/v3/depth`

Notes:
- Chainlink is not a required runtime dependency
- the current implementation does **not** require any API key
- Polymarket links / metadata may need periodic refresh logic if event URLs rotate

## Runtime requirements

- Python 3.12+
- Linux/macOS should work directly
- No third-party Python dependency is currently required

## Quick start

### 1. Create virtual environment

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -U pip
pip install -r requirements.txt
```

### 2. Run CLI mode

```bash
python btc_poly_5m.py
python btc_poly_5m.py --json
```

### 3. Run dashboard

```bash
python poly_dashboard/app.py
```

Open:

- local: `http://127.0.0.1:8787`

## API endpoints

When the dashboard is running:

- `GET /health` — health check
- `GET /api/config` — frontend config
- `GET /api/signal` — latest locked signal + live metrics
- `GET /api/chart` — chart data for local rendering
- `GET /api/history` — recent result history

## Project structure

```text
.
├── btc_poly_5m.py
├── poly_analyzer.py
├── poly_dashboard/
│   ├── app.js
│   ├── app.py
│   ├── index.html
│   └── style.css
├── requirements.txt
└── README.md
```

## Strategy summary

The analyzer is designed for **5-minute settlement prediction**, not broad trend prediction.

High-level logic:
- compare current price vs current 5-minute window open
- use 1m EMA / 1m momentum to judge short-term execution direction
- use 60s and 180s aggressive flow imbalance as confirmation
- use VWAP and near-book liquidity as low-weight confirmation
- use 5m trend only as background filter
- lock one decision per 5-minute window

## Important limitation

This tool is for **manual assistance only**.

It does **not**:
- guarantee profitability
- place orders
- manage position sizing automatically
- protect against spread, slippage, latency, or market microstructure noise

## Suggested Git workflow

```bash
git init
git add .
git commit -m "Initial commit: polymarket BTC 5m manual assistant"
```

## License

Private / owner-managed unless you choose otherwise.
