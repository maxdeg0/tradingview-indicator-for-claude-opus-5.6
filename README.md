# tradingview-indicator-for-claude-opus-5.6

> Plug a free TradingView Pine Script v6 candlestick & structure indicator directly into **Claude Opus 5.6** for a 24/7 autonomous paper-trading desk.

<p align="center">
  <img src="docs/preview.png" alt="TradingView Indicator for Claude Opus 5.6" width="100%" />
</p>

## What It Does

1. **TradingView Pine Script v6 Indicator (`indicator/opus_5_6_candle_packet.pine`)**
   - Computes multi-timeframe regime (**EMA 20 / 50 / 200** + HTF bias), **RSI(14)**, **ADX(14)**, **ATR(14)**, volume expansion ratio, **PDH/PDL**, and **BOS / CHoCH** market structure.
   - Scores every confirmed bar close with a **5-factor confluence score (0–100)** and dynamic **Entry / Stop (1R) / Target 1 (2R) / Target 2 (3R)** geometry.
   - Renders a sleek dark **CLAUDE OPUS 5.6** on-chart HUD table and fires structured JSON webhook packets (`LONG_SETUP`, `SHORT_SETUP`, `TRADE_UPDATE`).

2. **Claude Opus 5.6 Live Trading Desk (`agent/`)**
   - **`agent/packet_parser.py`** — Strictly validates incoming TradingView JSON payloads and price geometry.
   - **`agent/opus_desk.py`** — Evaluates setups via **Claude Opus 5.6** (`claude-opus-5-6` Messages API) with a deterministic offline/paper fallback, hard risk locks (**1% max risk/trade**, **3% daily drawdown circuit breaker**, **>= 70 confluence gate**), automatic **T1 partial profit + breakeven stop promotion**, persistent paper portfolio ledger, and an ANSI terminal desk display.
   - **`agent/webhook_server.py`** — Zero-dependency HTTP listener (`POST /webhook`, `GET /health`, `GET /status`) with shared-secret authentication.

## Repository Structure

```text
.
├── .github/workflows/ci.yml              # GitHub Actions pytest CI
├── agent/
│   ├── packet_parser.py                  # TradingView JSON packet schema & validator
│   ├── opus_desk.py                      # Claude Opus 5.6 desk, risk locks & paper ledger
│   └── webhook_server.py                 # Lightweight TradingView webhook listener
├── docs/
│   ├── ARCHITECTURE.md                   # System architecture & guardrail design
│   └── TRADINGVIEW_SETUP.md              # Step-by-step Pine Script & webhook guide
├── examples/
│   ├── eth_long_setup.json               # Sample ETHUSDT.P 4h LONG_SETUP packet
│   ├── btc_short_setup.json              # Sample BTCUSDT.P 4h SHORT_SETUP packet
│   ├── trade_update_t1.json              # Sample TARGET_1_HIT breakeven packet
│   └── demo_desk.py                      # Replay sample packets through the desk
├── indicator/
│   └── opus_5_6_candle_packet.pine       # TradingView Pine Script v6 indicator + HUD
├── tests/                                # Comprehensive pytest suite
├── CLAUDE.md                             # Claude Opus 5.6 autonomous desk rules
└── requirements.txt
```

## Quickstart

```bash
git clone https://github.com/maxdeg0/tradingview-indicator-for-claude-opus-5.6.git
cd tradingview-indicator-for-claude-opus-5.6

# 1. Replay sample packets through the live terminal desk (no API key required)
python3 examples/demo_desk.py

# 2. Run the webhook listener (paper mode)
export OPUS_WEBHOOK_SECRET="my-local-secret"
# Optional: enable Claude Opus 5.6 API reasoning
# export ANTHROPIC_API_KEY="sk-ant-..."
python3 -m agent.webhook_server --host 127.0.0.1 --port 8787

# 3. Run tests
pip install -r requirements.txt
pytest -v
```

See [`docs/TRADINGVIEW_SETUP.md`](docs/TRADINGVIEW_SETUP.md) for full instructions on pasting the Pine Script into TradingView and wiring webhook alerts.

## Disclaimer

This repository defaults strictly to **paper trading** and is provided for educational, research, and simulation purposes only. It is not financial advice and does not execute live exchange orders out of the box.
