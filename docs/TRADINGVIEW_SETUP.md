# TradingView Setup Guide

## 1. Add the Pine Script v6 Indicator
1. Open [TradingView](https://www.tradingview.com/chart/) on your target market (e.g. `ETHUSDT.P` or `BTCUSDT.P` on `4h` or `1h`).
2. Open the **Pine Editor** at the bottom of the screen.
3. Copy the entire contents of `indicator/opus_5_6_candle_packet.pine` and paste it into the editor.
4. Click **Save** and **Add to chart**.
5. Verify the **CLAUDE OPUS 5.6** dark HUD table renders in the top-right corner of your chart.

## 2. Start the Local Claude Opus 5.6 Desk
```bash
export OPUS_WEBHOOK_SECRET="choose-a-strong-secret"
# Optional: enable live Claude Opus 5.6 API calls
# export ANTHROPIC_API_KEY="sk-ant-..."

python3 -m agent.webhook_server --host 127.0.0.1 --port 8787
```

Expose port `8787` to TradingView using a tunnel of your choice (e.g., Cloudflare Tunnel or ngrok) to obtain an HTTPS webhook URL such as `https://your-tunnel.example/webhook`.

## 3. Configure the TradingView Alert
1. Click **Alert** (`Alt+A`) on the TradingView toolbar.
2. Set **Condition** to `Claude Opus 5.6 — Candle Packet & Desk HUD` -> **Any alert() function call**.
3. Open the **Notifications** tab, enable **Webhook URL**, and paste your `/webhook` endpoint.
4. In the indicator settings, paste the same `OPUS_WEBHOOK_SECRET` into **Optional Webhook Secret**.
5. Click **Create**. Every confirmed `LONG_SETUP`, `SHORT_SETUP`, or `TRADE_UPDATE` bar close will now stream directly to your Claude Opus 5.6 desk.
