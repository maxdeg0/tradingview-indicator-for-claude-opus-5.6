"""TradingView JSON packet validation and normalization for Claude Opus 5.6."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Literal, Union


class PacketValidationError(ValueError):
    """Raised when an incoming TradingView packet is malformed or violates geometry rules."""


@dataclass(frozen=True)
class SetupPacket:
    packet_type: Literal["LONG_SETUP", "SHORT_SETUP"]
    symbol: str
    timeframe: str
    timestamp: str
    direction: Literal["LONG", "SHORT"]
    score: int
    confluence_aligned: int
    confluence_total: int
    regime: str
    htf_bias: Literal["up", "down", "neutral"]
    entry: float
    stop: float
    target_1: float
    target_2: float
    rsi: float
    adx: float
    atr: float
    volume_ratio: float
    candle: str
    structure: str
    secret: str = ""

    @property
    def risk_per_unit(self) -> float:
        return abs(self.entry - self.stop)

    @property
    def reward_t1_r(self) -> float:
        return abs(self.target_1 - self.entry) / self.risk_per_unit

    @property
    def reward_t2_r(self) -> float:
        return abs(self.target_2 - self.entry) / self.risk_per_unit


@dataclass(frozen=True)
class TradeUpdatePacket:
    packet_type: Literal["TRADE_UPDATE"]
    event: Literal["TARGET_1_HIT", "TARGET_2_HIT", "STOP_HIT", "HEARTBEAT"]
    symbol: str
    timeframe: str
    timestamp: str
    direction: Literal["LONG", "SHORT"]
    price: float
    new_stop: float | None = None
    note: str = ""
    secret: str = ""


TradingPacket = Union[SetupPacket, TradeUpdatePacket]


def _normalize_timestamp(raw_ts: Any) -> str:
    if raw_ts is None or raw_ts == "":
        return datetime.now(timezone.utc).isoformat()
    if isinstance(raw_ts, (int, float)):
        ts_sec = raw_ts / 1000.0 if raw_ts > 1e11 else float(raw_ts)
        return datetime.fromtimestamp(ts_sec, tz=timezone.utc).isoformat()
    s = str(raw_ts).strip()
    if s.isdigit():
        val = int(s)
        ts_sec = val / 1000.0 if val > 1e11 else float(val)
        return datetime.fromtimestamp(ts_sec, tz=timezone.utc).isoformat()
    return s


def _req_float(data: dict[str, Any], key: str, positive: bool = False) -> float:
    if key not in data or data[key] is None:
        raise PacketValidationError(f"Missing required numeric field: '{key}'")
    try:
        val = float(data[key])
    except (TypeError, ValueError) as exc:
        raise PacketValidationError(f"Field '{key}' must be numeric, got {data[key]!r}") from exc
    if positive and val <= 0:
        raise PacketValidationError(f"Field '{key}' must be > 0, got {val}")
    return val


def _req_int(data: dict[str, Any], key: str, min_val: int | None = None, max_val: int | None = None) -> int:
    if key not in data or data[key] is None:
        raise PacketValidationError(f"Missing required integer field: '{key}'")
    try:
        val = int(round(float(data[key])))
    except (TypeError, ValueError) as exc:
        raise PacketValidationError(f"Field '{key}' must be an integer, got {data[key]!r}") from exc
    if min_val is not None and val < min_val:
        raise PacketValidationError(f"Field '{key}' must be >= {min_val}, got {val}")
    if max_val is not None and val > max_val:
        raise PacketValidationError(f"Field '{key}' must be <= {max_val}, got {val}")
    return val


def _req_str(data: dict[str, Any], key: str) -> str:
    val = str(data.get(key, "")).strip()
    if not val:
        raise PacketValidationError(f"Missing required string field: '{key}'")
    return val


def parse_packet(raw: str | bytes | dict[str, Any]) -> TradingPacket:
    """Parse and strictly validate a TradingView JSON webhook packet."""
    if isinstance(raw, (str, bytes)):
        try:
            data = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise PacketValidationError(f"Invalid JSON payload: {exc}") from exc
    elif isinstance(raw, dict):
        data = raw
    else:
        raise PacketValidationError(f"Unsupported packet input type: {type(raw).__name__}")

    if not isinstance(data, dict):
        raise PacketValidationError("Packet JSON must decode to an object")

    packet_type = str(data.get("packet_type", "")).strip().upper()
    symbol = _req_str(data, "symbol").upper()
    timeframe = _req_str(data, "timeframe")
    timestamp = _normalize_timestamp(data.get("timestamp"))
    secret = str(data.get("secret", ""))

    if packet_type in ("LONG_SETUP", "SHORT_SETUP"):
        expected_dir: Literal["LONG", "SHORT"] = "LONG" if packet_type == "LONG_SETUP" else "SHORT"
        direction = str(data.get("direction", expected_dir)).strip().upper()
        if direction != expected_dir:
            raise PacketValidationError(
                f"Direction '{direction}' does not match packet_type '{packet_type}'"
            )

        entry = _req_float(data, "entry", positive=True)
        stop = _req_float(data, "stop", positive=True)
        target_1 = _req_float(data, "target_1", positive=True)
        target_2 = _req_float(data, "target_2", positive=True)

        if expected_dir == "LONG":
            if not (stop < entry < target_1 < target_2):
                raise PacketValidationError(
                    f"Invalid LONG price geometry: require stop ({stop}) < entry ({entry}) "
                    f"< target_1 ({target_1}) < target_2 ({target_2})"
                )
        else:
            if not (target_2 < target_1 < entry < stop):
                raise PacketValidationError(
                    f"Invalid SHORT price geometry: require target_2 ({target_2}) < target_1 ({target_1}) "
                    f"< entry ({entry}) < stop ({stop})"
                )

        score = _req_int(data, "score", min_val=0, max_val=100)
        confluence_aligned = _req_int(data, "confluence_aligned", min_val=0, max_val=5)
        confluence_total = _req_int(data, "confluence_total", min_val=1, max_val=10)
        htf_bias_raw = str(data.get("htf_bias", "neutral")).strip().lower()
        if htf_bias_raw not in ("up", "down", "neutral"):
            htf_bias_raw = "neutral"

        return SetupPacket(
            packet_type=packet_type,  # type: ignore[arg-type]
            symbol=symbol,
            timeframe=timeframe,
            timestamp=timestamp,
            direction=expected_dir,
            score=score,
            confluence_aligned=confluence_aligned,
            confluence_total=confluence_total,
            regime=str(data.get("regime", "Unknown")).strip(),
            htf_bias=htf_bias_raw,  # type: ignore[arg-type]
            entry=entry,
            stop=stop,
            target_1=target_1,
            target_2=target_2,
            rsi=_req_float(data, "rsi"),
            adx=_req_float(data, "adx"),
            atr=_req_float(data, "atr", positive=True),
            volume_ratio=_req_float(data, "volume_ratio", positive=True),
            candle=str(data.get("candle", "Unknown")).strip(),
            structure=str(data.get("structure", "Unknown")).strip(),
            secret=secret,
        )

    if packet_type == "TRADE_UPDATE":
        event = str(data.get("event", "")).strip().upper()
        if event not in ("TARGET_1_HIT", "TARGET_2_HIT", "STOP_HIT", "HEARTBEAT"):
            raise PacketValidationError(f"Unsupported TRADE_UPDATE event: '{event}'")
        direction_raw = str(data.get("direction", "")).strip().upper()
        if direction_raw not in ("LONG", "SHORT"):
            raise PacketValidationError(f"Invalid direction for TRADE_UPDATE: '{direction_raw}'")
        price = _req_float(data, "price", positive=True)
        new_stop = float(data["new_stop"]) if data.get("new_stop") is not None else None
        return TradeUpdatePacket(
            packet_type="TRADE_UPDATE",
            event=event,  # type: ignore[arg-type]
            symbol=symbol,
            timeframe=timeframe,
            timestamp=timestamp,
            direction=direction_raw,  # type: ignore[arg-type]
            price=price,
            new_stop=new_stop,
            note=str(data.get("note", "")).strip(),
            secret=secret,
        )

    raise PacketValidationError(
        f"Unsupported packet_type '{packet_type}'. Expected LONG_SETUP, SHORT_SETUP, or TRADE_UPDATE."
    )
