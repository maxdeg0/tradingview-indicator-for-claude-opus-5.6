"""Unit tests for agent.packet_parser."""

from __future__ import annotations

import json
import pytest

from agent.packet_parser import PacketValidationError, SetupPacket, TradeUpdatePacket, parse_packet


def _valid_long() -> dict:
    return {
        "packet_type": "LONG_SETUP",
        "symbol": "ETHUSDT.P",
        "timeframe": "4h",
        "timestamp": "1735056000000",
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


def test_parse_valid_long_setup_from_json_string() -> None:
    pkt = parse_packet(json.dumps(_valid_long()))
    assert isinstance(pkt, SetupPacket)
    assert pkt.symbol == "ETHUSDT.P"
    assert pkt.direction == "LONG"
    assert pkt.risk_per_unit == pytest.approx(60.0)
    assert pkt.reward_t1_r == pytest.approx(2.0)
    assert pkt.reward_t2_r == pytest.approx(3.0)
    assert "T" in pkt.timestamp


def test_parse_valid_short_setup() -> None:
    data = {
        "packet_type": "SHORT_SETUP",
        "symbol": "BTCUSDT.P",
        "timeframe": "4h",
        "direction": "SHORT",
        "score": 84,
        "confluence_aligned": 5,
        "confluence_total": 5,
        "htf_bias": "down",
        "entry": 94200.0,
        "stop": 95000.0,
        "target_1": 92600.0,
        "target_2": 91800.0,
        "rsi": 31.0,
        "adx": 36.0,
        "atr": 640.0,
        "volume_ratio": 1.9,
    }
    pkt = parse_packet(data)
    assert isinstance(pkt, SetupPacket)
    assert pkt.direction == "SHORT"
    assert pkt.reward_t1_r == pytest.approx(2.0)


def test_parse_valid_trade_update() -> None:
    pkt = parse_packet({
        "packet_type": "TRADE_UPDATE",
        "event": "TARGET_1_HIT",
        "symbol": "ETHUSDT.P",
        "timeframe": "4h",
        "direction": "LONG",
        "price": 3540.0,
        "new_stop": 3420.0,
    })
    assert isinstance(pkt, TradeUpdatePacket)
    assert pkt.event == "TARGET_1_HIT"
    assert pkt.new_stop == pytest.approx(3420.0)


def test_rejects_invalid_long_geometry() -> None:
    bad = _valid_long()
    bad["stop"] = 3500.0  # above entry for a LONG
    with pytest.raises(PacketValidationError, match="Invalid LONG price geometry"):
        parse_packet(bad)


def test_rejects_direction_mismatch() -> None:
    bad = _valid_long()
    bad["direction"] = "SHORT"
    with pytest.raises(PacketValidationError, match="does not match"):
        parse_packet(bad)


def test_rejects_out_of_range_score() -> None:
    bad = _valid_long()
    bad["score"] = 140
    with pytest.raises(PacketValidationError, match="must be <= 100"):
        parse_packet(bad)


def test_rejects_malformed_json() -> None:
    with pytest.raises(PacketValidationError, match="Invalid JSON"):
        parse_packet("{not valid json")
