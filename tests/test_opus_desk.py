"""Unit tests for agent.opus_desk (confluence gating, risk locks, BE promotion, PnL)."""

from __future__ import annotations

from pathlib import Path
import pytest

from agent.opus_desk import DeskConfig, OpusTradingDesk
from agent.packet_parser import parse_packet


def _eth_long(**overrides) -> dict:
    base = {
        "packet_type": "LONG_SETUP",
        "symbol": "ETHUSDT.P",
        "timeframe": "4h",
        "timestamp": "2026-12-24T16:00:00Z",
        "direction": "LONG",
        "score": 87,
        "confluence_aligned": 5,
        "confluence_total": 5,
        "regime": "Trend up",
        "htf_bias": "up",
        "entry": 3420.0,
        "stop": 3360.0,
        "target_1": 3540.0,
        "target_2": 3600.0,
        "rsi": 62.4,
        "adx": 34.8,
        "atr": 48.5,
        "volume_ratio": 2.1,
        "candle": "Bullish marubozu",
        "structure": "Bullish BOS",
    }
    base.update(overrides)
    return base


def test_confluence_gate_rejects_low_score() -> None:
    desk = OpusTradingDesk()
    dec = desk.process_packet(parse_packet(_eth_long(score=64)))
    assert dec.action == "REJECT"
    assert dec.source == "risk-lock"
    assert "below minimum" in dec.reason
    assert len(desk.positions) == 0


def test_enters_position_with_strict_1pct_risk_sizing() -> None:
    desk = OpusTradingDesk(DeskConfig(starting_equity=10_000.0, max_risk_per_trade_pct=0.01))
    dec = desk.process_packet(parse_packet(_eth_long()))
    assert dec.action == "ENTER_LONG"
    assert dec.position is not None
    assert dec.position.risk_usd == pytest.approx(100.0)
    # entry=3420, stop=3360 -> risk_per_unit=60 -> qty = 100 / 60 = 1.666667
    assert dec.position.quantity == pytest.approx(100.0 / 60.0, rel=1e-4)


def test_t1_hit_realizes_partial_and_moves_stop_to_breakeven() -> None:
    desk = OpusTradingDesk(DeskConfig(starting_equity=10_000.0))
    desk.process_packet(parse_packet(_eth_long()))

    t1 = parse_packet({
        "packet_type": "TRADE_UPDATE",
        "event": "TARGET_1_HIT",
        "symbol": "ETHUSDT.P",
        "timeframe": "4h",
        "direction": "LONG",
        "price": 3540.0,
        "new_stop": 3420.0,
    })
    dec = desk.process_packet(t1)
    assert dec.action == "MOVE_STOP_BE"
    pos = desk.positions["ETHUSDT.P"]
    assert pos.t1_hit is True
    assert pos.risk_free is True
    assert pos.stop == pytest.approx(pos.entry)
    # 50% of 1.666667 qty * (3540 - 3420) = 100.00 realized (+1.0R)
    assert pos.realized_pnl_usd == pytest.approx(100.0, abs=0.05)
    assert desk.equity == pytest.approx(10_100.0, abs=0.05)


def test_t2_closes_position_and_books_full_pnl() -> None:
    desk = OpusTradingDesk(DeskConfig(starting_equity=10_000.0))
    desk.process_packet(parse_packet(_eth_long()))
    desk.process_packet(parse_packet({
        "packet_type": "TRADE_UPDATE",
        "event": "TARGET_1_HIT",
        "symbol": "ETHUSDT.P",
        "timeframe": "4h",
        "direction": "LONG",
        "price": 3540.0,
    }))
    dec = desk.process_packet(parse_packet({
        "packet_type": "TRADE_UPDATE",
        "event": "TARGET_2_HIT",
        "symbol": "ETHUSDT.P",
        "timeframe": "4h",
        "direction": "LONG",
        "price": 3600.0,
    }))
    assert dec.action == "CLOSE_POSITION"
    assert "ETHUSDT.P" not in desk.positions
    assert len(desk.closed_positions) == 1
    # 50% at +2R ($100) + 50% at +3R ($150) = +$250 total
    assert desk.equity == pytest.approx(10_250.0, abs=0.1)


def test_daily_drawdown_lock_blocks_new_entries() -> None:
    desk = OpusTradingDesk(DeskConfig(starting_equity=10_000.0, max_daily_drawdown_pct=0.03))
    desk.day_realized_pnl = -310.0  # 3.1% drawdown
    assert desk.is_drawdown_locked is True

    dec = desk.process_packet(parse_packet(_eth_long()))
    assert dec.action == "REJECT"
    assert dec.source == "risk-lock"
    assert "drawdown lock" in dec.reason.lower()


def test_prevents_duplicate_open_symbol_and_persists_state(tmp_path: Path) -> None:
    state_file = tmp_path / "desk_state.json"
    desk = OpusTradingDesk(DeskConfig(state_path=str(state_file)))
    first = desk.process_packet(parse_packet(_eth_long()))
    assert first.action == "ENTER_LONG"

    dup = desk.process_packet(parse_packet(_eth_long()))
    assert dup.action == "REJECT"
    assert "already open" in dup.reason.lower()

    reloaded = OpusTradingDesk(DeskConfig(state_path=str(state_file)))
    assert "ETHUSDT.P" in reloaded.positions
    assert "CLAUDE OPUS 5.6" in reloaded.render_terminal_dashboard({"ETHUSDT.P": 3500.0})
