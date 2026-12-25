"""Replay sample TradingView packets through the Claude Opus 5.6 Live Trading Desk."""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agent.opus_desk import DeskConfig, OpusTradingDesk
from agent.packet_parser import parse_packet


def main() -> None:
    examples_dir = Path(__file__).resolve().parent
    desk = OpusTradingDesk(DeskConfig(starting_equity=10_000.0))

    sequence = [
        examples_dir / "eth_long_setup.json",
        examples_dir / "trade_update_t1.json",
    ]

    for path in sequence:
        payload = json.loads(path.read_text(encoding="utf-8"))
        packet = parse_packet(payload)
        decision = desk.process_packet(packet)
        print(f"-> {path.name}: {decision.action} ({decision.symbol}) | {decision.reason}")

    print()
    print(desk.render_terminal_dashboard(mark_prices={"ETHUSDT.P": 3556.80}))


if __name__ == "__main__":
    main()
