# CLAUDE.md — Claude Opus 5.6 Autonomous Trading Desk

This repository pairs a TradingView Pine Script v6 candlestick/structure packet indicator (`indicator/opus_5_6_candle_packet.pine`) with a Python decision and paper-execution desk (`agent/`) built for **Claude Opus 5.6** (`claude-opus-5-6`).

## Operating Rules

1. **Paper Trading First:** The desk defaults strictly to `mode="paper"`. Never wire live exchange execution without explicit human review, API key scoping, and independent risk controls.
2. **Confluence Gate:** Reject any `LONG_SETUP` or `SHORT_SETUP` packet whose 5-factor confluence score is below `70` (or fewer than `4` of `5` aligned factors).
3. **Hard Risk Locks:**
   - Maximum risk per trade: `1.0%` of current account equity (default `$100` on a `$10,000` paper account).
   - Maximum daily drawdown lock: `3.0%` of starting day equity. Once tripped, all new entries are blocked until the next UTC session.
   - Maximum concurrent open positions: `3`.
   - Never open duplicate positions on the same symbol in the same direction.
4. **Breakeven Stop Promotion:** On any `TRADE_UPDATE` packet reporting `event="TARGET_1_HIT"`, immediately move the active position's stop loss to entry (`breakeven`), realize partial profit (default `50%` size at T1), and mark the remaining runner `risk_free=True`.
5. **Structured Packet Contract:** Only act on validated packets parsed by `agent.packet_parser.parse_packet`. Reject malformed JSON, missing stop/target geometry, or invalid risk-to-reward (`< 1.5R`).

## Development Commands

```bash
# Run full test suite
pytest -v

# Replay sample packets through the live terminal desk
python3 examples/demo_desk.py

# Start the TradingView webhook listener (defaults to 127.0.0.1:8787, paper mode)
python3 -m agent.webhook_server --host 127.0.0.1 --port 8787
```
