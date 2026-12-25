"""Claude Opus 5.6 Live Trading Desk: decision engine, risk locks, and paper ledger."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from .packet_parser import SetupPacket, TradeUpdatePacket, TradingPacket


@dataclass
class DeskConfig:
    model: str = "claude-opus-5-6"
    mode: Literal["paper"] = "paper"
    starting_equity: float = 10_000.0
    max_risk_per_trade_pct: float = 0.01       # 1.0% of equity per trade
    max_daily_drawdown_pct: float = 0.03       # 3.0% daily drawdown circuit breaker
    max_open_positions: int = 3
    min_confluence_score: int = 70
    min_confluence_aligned: int = 4
    min_reward_t1_r: float = 1.5
    t1_partial_close_ratio: float = 0.50       # Realize 50% at T1, move stop to breakeven
    use_anthropic_api: bool = False            # Enable when ANTHROPIC_API_KEY is set
    state_path: str | None = None              # Optional JSON ledger persistence path


@dataclass
class PaperPosition:
    symbol: str
    timeframe: str
    direction: Literal["LONG", "SHORT"]
    entry: float
    stop: float
    initial_stop: float
    target_1: float
    target_2: float
    quantity: float
    remaining_quantity: float
    risk_usd: float
    score: int
    opened_at: str
    t1_hit: bool = False
    risk_free: bool = False
    realized_pnl_usd: float = 0.0
    status: Literal["OPEN", "CLOSED"] = "OPEN"
    closed_at: str | None = None
    close_reason: str | None = None

    @property
    def risk_per_unit(self) -> float:
        return abs(self.entry - self.initial_stop)

    def unrealized_pnl_usd(self, mark_price: float) -> float:
        if self.status != "OPEN":
            return 0.0
        delta = (mark_price - self.entry) if self.direction == "LONG" else (self.entry - mark_price)
        return round(delta * self.remaining_quantity, 2)

    def open_r(self, mark_price: float) -> float:
        if self.risk_usd <= 0:
            return 0.0
        total_pnl = self.realized_pnl_usd + self.unrealized_pnl_usd(mark_price)
        return round(total_pnl / self.risk_usd, 2)


@dataclass
class DeskDecision:
    action: Literal["ENTER_LONG", "ENTER_SHORT", "REJECT", "MOVE_STOP_BE", "CLOSE_POSITION", "HOLD"]
    symbol: str
    confidence: int
    reason: str
    source: Literal["claude-opus-5-6", "deterministic-fallback", "risk-lock"]
    position: PaperPosition | None = None
    details: dict[str, Any] = field(default_factory=dict)


class OpusTradingDesk:
    """Autonomous paper trading desk driven by TradingView packets and Claude Opus 5.6."""

    def __init__(self, config: DeskConfig | None = None) -> None:
        self.config = config or DeskConfig()
        self.equity: float = self.config.starting_equity
        self.day_start_equity: float = self.config.starting_equity
        self.day_realized_pnl: float = 0.0
        self.positions: dict[str, PaperPosition] = {}
        self.closed_positions: list[PaperPosition] = []
        self.event_log: list[str] = []

        if self.config.state_path and Path(self.config.state_path).exists():
            self._load_state(self.config.state_path)

    @property
    def daily_drawdown_pct(self) -> float:
        if self.day_start_equity <= 0:
            return 0.0
        loss = max(0.0, -self.day_realized_pnl)
        return loss / self.day_start_equity

    @property
    def is_drawdown_locked(self) -> bool:
        return self.daily_drawdown_pct >= self.config.max_daily_drawdown_pct

    @property
    def total_return_pct(self) -> float:
        if self.config.starting_equity <= 0:
            return 0.0
        return ((self.equity - self.config.starting_equity) / self.config.starting_equity) * 100.0

    def process_packet(self, packet: TradingPacket) -> DeskDecision:
        if isinstance(packet, SetupPacket):
            decision = self._handle_setup(packet)
        else:
            decision = self._handle_trade_update(packet)

        self._persist_state()
        return decision

    def _handle_setup(self, packet: SetupPacket) -> DeskDecision:
        if self.is_drawdown_locked:
            return self._record_reject(
                packet.symbol,
                f"Daily drawdown lock active ({self.daily_drawdown_pct:.2%} >= {self.config.max_daily_drawdown_pct:.2%})",
            )

        if packet.symbol in self.positions:
            return self._record_reject(
                packet.symbol,
                f"Position already open on {packet.symbol} ({self.positions[packet.symbol].direction})",
            )

        if len(self.positions) >= self.config.max_open_positions:
            return self._record_reject(
                packet.symbol,
                f"Max open positions reached ({len(self.positions)}/{self.config.max_open_positions})",
            )

        if packet.score < self.config.min_confluence_score:
            return self._record_reject(
                packet.symbol,
                f"Confluence score {packet.score} below minimum {self.config.min_confluence_score}",
            )

        if packet.confluence_aligned < self.config.min_confluence_aligned:
            return self._record_reject(
                packet.symbol,
                f"Aligned factors {packet.confluence_aligned}/{packet.confluence_total} below minimum {self.config.min_confluence_aligned}",
            )

        if packet.reward_t1_r < self.config.min_reward_t1_r:
            return self._record_reject(
                packet.symbol,
                f"Target 1 R-multiple {packet.reward_t1_r:.2f}R below minimum {self.config.min_reward_t1_r:.2f}R",
            )

        approved, confidence, rationale, source = self._consult_opus(packet)
        if not approved:
            self._log(f"decision: REJECT {packet.symbol} · {rationale}")
            return DeskDecision(
                action="REJECT",
                symbol=packet.symbol,
                confidence=confidence,
                reason=rationale,
                source=source,
            )

        risk_usd = round(self.equity * self.config.max_risk_per_trade_pct, 2)
        qty = round(risk_usd / packet.risk_per_unit, 6)

        pos = PaperPosition(
            symbol=packet.symbol,
            timeframe=packet.timeframe,
            direction=packet.direction,
            entry=packet.entry,
            stop=packet.stop,
            initial_stop=packet.stop,
            target_1=packet.target_1,
            target_2=packet.target_2,
            quantity=qty,
            remaining_quantity=qty,
            risk_usd=risk_usd,
            score=packet.score,
            opened_at=packet.timestamp,
        )
        self.positions[packet.symbol] = pos

        action: Literal["ENTER_LONG", "ENTER_SHORT"] = (
            "ENTER_LONG" if packet.direction == "LONG" else "ENTER_SHORT"
        )
        self._log(
            f"order placed {packet.direction} {qty:.4f} {packet.symbol} @ {packet.entry:,.2f} "
            f"[paper] filled | stop {packet.stop:,.2f} | T1 {packet.target_1:,.2f} | T2 {packet.target_2:,.2f}"
        )
        return DeskDecision(
            action=action,
            symbol=packet.symbol,
            confidence=confidence,
            reason=rationale,
            source=source,
            position=pos,
            details={"risk_usd": risk_usd, "quantity": qty},
        )

    def _handle_trade_update(self, packet: TradeUpdatePacket) -> DeskDecision:
        pos = self.positions.get(packet.symbol)
        if pos is None:
            return self._record_reject(packet.symbol, f"No active position found for {packet.symbol}")

        if packet.event == "TARGET_1_HIT":
            if pos.t1_hit:
                return DeskDecision(
                    action="HOLD",
                    symbol=packet.symbol,
                    confidence=90,
                    reason="Target 1 already processed; stop remains at breakeven",
                    source="deterministic-fallback",
                    position=pos,
                )

            close_qty = round(pos.remaining_quantity * self.config.t1_partial_close_ratio, 6)
            delta = (packet.price - pos.entry) if pos.direction == "LONG" else (pos.entry - packet.price)
            realized = round(delta * close_qty, 2)

            pos.remaining_quantity = round(pos.remaining_quantity - close_qty, 6)
            pos.realized_pnl_usd = round(pos.realized_pnl_usd + realized, 2)
            pos.stop = pos.entry
            pos.t1_hit = True
            pos.risk_free = True

            self.equity = round(self.equity + realized, 2)
            self.day_realized_pnl = round(self.day_realized_pnl + realized, 2)

            self._log(
                f"action: stop -> entry {pos.entry:,.2f} [paper] risk-free | "
                f"T1 partial +${realized:,.2f}"
            )
            return DeskDecision(
                action="MOVE_STOP_BE",
                symbol=packet.symbol,
                confidence=95,
                reason=(
                    f"Target 1 hit @ {packet.price:,.2f}. Realized ${realized:,.2f} on "
                    f"{self.config.t1_partial_close_ratio:.0%} size and moved stop to entry ({pos.entry:,.2f})."
                ),
                source="deterministic-fallback",
                position=pos,
                details={"realized_pnl_usd": realized, "new_stop": pos.stop},
            )

        if packet.event in ("TARGET_2_HIT", "STOP_HIT"):
            delta = (packet.price - pos.entry) if pos.direction == "LONG" else (pos.entry - packet.price)
            realized = round(delta * pos.remaining_quantity, 2)

            pos.realized_pnl_usd = round(pos.realized_pnl_usd + realized, 2)
            pos.remaining_quantity = 0.0
            pos.status = "CLOSED"
            pos.closed_at = packet.timestamp
            pos.close_reason = packet.event

            self.equity = round(self.equity + realized, 2)
            self.day_realized_pnl = round(self.day_realized_pnl + realized, 2)

            del self.positions[packet.symbol]
            self.closed_positions.append(pos)

            self._log(
                f"position closed {pos.direction} {packet.symbol} ({packet.event}) @ {packet.price:,.2f} "
                f"| leg PnL ${realized:+,.2f} | total PnL ${pos.realized_pnl_usd:+,.2f}"
            )
            return DeskDecision(
                action="CLOSE_POSITION",
                symbol=packet.symbol,
                confidence=98,
                reason=f"Closed {packet.symbol} on {packet.event} @ {packet.price:,.2f} (total PnL ${pos.realized_pnl_usd:+,.2f})",
                source="deterministic-fallback",
                position=pos,
                details={"leg_pnl_usd": realized, "total_pnl_usd": pos.realized_pnl_usd},
            )

        open_r = pos.open_r(packet.price)
        self._log(f"decision: HOLD {pos.direction} {packet.symbol} @ {packet.price:,.2f} ({open_r:+.2f}R)")
        return DeskDecision(
            action="HOLD",
            symbol=packet.symbol,
            confidence=85,
            reason=f"Holding {pos.direction} {packet.symbol}; mark {packet.price:,.2f} ({open_r:+.2f}R), next target {pos.target_2:,.2f}",
            source="deterministic-fallback",
            position=pos,
            details={"open_r": open_r},
        )

    def _consult_opus(
        self, packet: SetupPacket
    ) -> tuple[bool, int, str, Literal["claude-opus-5-6", "deterministic-fallback"]]:
        api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
        if self.config.use_anthropic_api and api_key:
            try:
                return self._call_anthropic_messages(packet, api_key)
            except Exception as exc:
                self._log(f"warn: Anthropic API unavailable ({exc}); falling back to deterministic policy")

        htf_aligned = (packet.direction == "LONG" and packet.htf_bias == "up") or (
            packet.direction == "SHORT" and packet.htf_bias == "down"
        )
        if not htf_aligned and packet.score < 85:
            return (
                False,
                62,
                f"Counter-HTF setup ({packet.direction} vs HTF {packet.htf_bias}) requires score >= 85",
                "deterministic-fallback",
            )

        confidence = min(96, max(70, int(round(packet.score * 0.95 + (4 if packet.volume_ratio >= 1.5 else 0)))))
        rationale = (
            f"{packet.structure}, {packet.volume_ratio:.1f}x volume, HTF {packet.htf_bias}, "
            f"{packet.confluence_aligned}/{packet.confluence_total} factors aligned"
        )
        self._log(f"read: {rationale}")
        self._log(f"decision: {packet.direction} · confidence {confidence}")
        return True, confidence, rationale, "deterministic-fallback"

    def _call_anthropic_messages(
        self, packet: SetupPacket, api_key: str
    ) -> tuple[bool, int, str, Literal["claude-opus-5-6"]]:
        system_prompt = (
            "You are Claude Opus 5.6 running a strict quantitative paper-trading desk. "
            'Respond ONLY with JSON: {"approve": bool, "confidence": int(0-100), "reason": str}.'
        )
        user_payload = json.dumps(asdict(packet), indent=2)
        body = json.dumps(
            {
                "model": self.config.model,
                "max_tokens": 256,
                "system": system_prompt,
                "messages": [
                    {
                        "role": "user",
                        "content": f"Evaluate this TradingView setup packet:\n{user_payload}",
                    }
                ],
            }
        ).encode("utf-8")

        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=body,
            headers={
                "Content-Type": "application/json",
                "x-api-key": api_key,
                "anthropic-version": "2023-06-01",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=20) as resp:
            raw = json.loads(resp.read().decode("utf-8"))

        text_blocks = [b.get("text", "") for b in raw.get("content", []) if b.get("type") == "text"]
        parsed = json.loads("\n".join(text_blocks).strip())
        return (
            bool(parsed.get("approve", False)),
            int(parsed.get("confidence", 75)),
            str(parsed.get("reason", "Evaluated by Claude Opus 5.6")),
            "claude-opus-5-6",
        )

    def _record_reject(self, symbol: str, reason: str) -> DeskDecision:
        self._log(f"risk-lock: REJECT {symbol} · {reason}")
        return DeskDecision(
            action="REJECT",
            symbol=symbol,
            confidence=0,
            reason=reason,
            source="risk-lock",
        )

    def _log(self, msg: str) -> None:
        ts = datetime.now(timezone.utc).strftime("%b %d %H:%M")
        self.event_log.append(f"[{ts}] {msg}")

    def _persist_state(self) -> None:
        if not self.config.state_path:
            return
        payload = {
            "equity": self.equity,
            "day_start_equity": self.day_start_equity,
            "day_realized_pnl": self.day_realized_pnl,
            "positions": {k: asdict(v) for k, v in self.positions.items()},
            "closed_positions": [asdict(v) for v in self.closed_positions],
            "event_log": self.event_log[-100:],
        }
        Path(self.config.state_path).write_text(json.dumps(payload, indent=2), encoding="utf-8")

    def _load_state(self, path: str) -> None:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self.equity = float(data.get("equity", self.config.starting_equity))
        self.day_start_equity = float(data.get("day_start_equity", self.config.starting_equity))
        self.day_realized_pnl = float(data.get("day_realized_pnl", 0.0))
        self.positions = {
            k: PaperPosition(**v) for k, v in data.get("positions", {}).items()
        }
        self.closed_positions = [PaperPosition(**v) for v in data.get("closed_positions", [])]
        self.event_log = list(data.get("event_log", []))

    def render_terminal_dashboard(self, mark_prices: dict[str, float] | None = None) -> str:
        """Render a crisp ANSI-colored terminal status board."""
        marks = mark_prices or {}
        cyan, green, amber, dim, reset, bold = (
            "\033[36m",
            "\033[32m",
            "\033[33m",
            "\033[90m",
            "\033[0m",
            "\033[1m",
        )
        lines = [
            f"{cyan}╭──────────────────────────────────────────────────────────────╮{reset}",
            f"{cyan}│{reset}  {bold}◆ CLAUDE OPUS 5.6 · LIVE TRADING DESK{reset}                        {cyan}│{reset}",
            f"{cyan}│{reset}    {green}● persistent mode{reset} · mode={self.config.mode} · model={self.config.model}   {cyan}│{reset}",
            f"{cyan}╰──────────────────────────────────────────────────────────────╯{reset}",
            f"  paper account   ${self.config.starting_equity:,.2f} -> {green}{bold}${self.equity:,.2f}{reset}  ({self.total_return_pct:+.2f}%)",
        ]
        if not self.positions:
            lines.append(f"  open trades     {dim}none (scanning){reset}")
        else:
            for sym, pos in self.positions.items():
                mark = marks.get(sym, pos.entry)
                pnl = pos.realized_pnl_usd + pos.unrealized_pnl_usd(mark)
                r_mult = pos.open_r(mark)
                tag = f"{green}risk-free{reset}" if pos.risk_free else f"{amber}active{reset}"
                lines.append(
                    f"  open trade      {bold}{pos.direction} {pos.remaining_quantity:.4f} {sym}{reset}  "
                    f"{green}${pnl:+,.2f} ({r_mult:+.2f}R){reset}  {tag}"
                )
        lines.append("")
        for entry in self.event_log[-8:]:
            lines.append(f"  {dim}{entry}{reset}")
        return "\n".join(lines)
