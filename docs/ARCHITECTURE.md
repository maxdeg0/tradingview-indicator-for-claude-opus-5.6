# Architecture Overview

```
┌──────────────────────────────────┐       JSON Webhook        ┌───────────────────────────────────┐
│  TradingView Pine Script v6      │  ───────────────────────▶ │  agent/webhook_server.py          │
│  indicator/opus_5_6_candle_      │   LONG_SETUP /            │  POST /webhook · GET /status      │
│  packet.pine                     │   SHORT_SETUP /           └────────────────┬──────────────────┘
│  · EMA 20/50/200 + HTF bias      │   TRADE_UPDATE                             │
│  · RSI(14), ADX(14), ATR(14)     │                                            ▼
│  · Volume expansion, PDH/PDL     │                           ┌───────────────────────────────────┐
│  · BOS/CHoCH + 5-factor score    │                           │  agent/packet_parser.py           │
│  · On-chart HUD + Risk/Reward    │                           │  Strict schema & price geometry   │
└──────────────────────────────────┘                           └────────────────┬──────────────────┘
                                                                                │
                                                                                ▼
                                                               ┌───────────────────────────────────┐
                                                               │  agent/opus_desk.py               │
                                                               │  · Hard risk locks (1% / 3% DD)   │
                                                               │  · Claude Opus 5.6 API / fallback │
                                                               │  · T1 partial + breakeven stop    │
                                                               │  · Persistent paper ledger + HUD  │
                                                               └───────────────────────────────────┘
```

## Design Principles

1. **Deterministic Guardrails Around LLM Reasoning:** Claude Opus 5.6 evaluates market context and setup quality, while hard risk rules (confluence threshold, position sizing, max open positions, daily drawdown lock, and breakeven stop promotion) are enforced in Python before any order is simulated.
2. **Zero-Dependency Core Runtime:** The webhook server, parser, paper ledger, and Anthropic Messages API client use Python 3.10+ stdlib only, keeping deployment lightweight and auditable.
3. **Structured Candle Packets:** Instead of passing raw screenshots or noisy price ticks, the Pine Script indicator compresses multi-timeframe regime, structure, momentum, and R-multiple geometry into a compact JSON packet emitted once per confirmed bar close.
