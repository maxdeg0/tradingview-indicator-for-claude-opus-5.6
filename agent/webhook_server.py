"""Lightweight stdlib HTTP webhook server for TradingView -> Claude Opus 5.6."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .opus_desk import DeskConfig, OpusTradingDesk
from .packet_parser import PacketValidationError, parse_packet


def create_server(
    host: str = "127.0.0.1",
    port: int = 8787,
    desk: OpusTradingDesk | None = None,
    webhook_secret: str = "",
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer bound to the given OpusTradingDesk instance."""
    active_desk = desk or OpusTradingDesk()
    expected_secret = webhook_secret

    class WebhookHandler(BaseHTTPRequestHandler):
        def _send_json(self, status: int, payload: dict[str, Any]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(
                    HTTPStatus.OK,
                    {"ok": True, "model": active_desk.config.model, "mode": active_desk.config.mode},
                )
                return
            if self.path == "/status":
                self._send_json(
                    HTTPStatus.OK,
                    {
                        "equity": active_desk.equity,
                        "total_return_pct": round(active_desk.total_return_pct, 4),
                        "daily_drawdown_pct": round(active_desk.daily_drawdown_pct, 4),
                        "drawdown_locked": active_desk.is_drawdown_locked,
                        "open_positions": {k: asdict(v) for k, v in active_desk.positions.items()},
                        "closed_count": len(active_desk.closed_positions),
                    },
                )
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})

        def do_POST(self) -> None:
            if self.path != "/webhook":
                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Not found"})
                return

            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length > 0 else b""
            try:
                packet = parse_packet(body)
            except PacketValidationError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})
                return

            if expected_secret and packet.secret != expected_secret:
                self._send_json(HTTPStatus.UNAUTHORIZED, {"ok": False, "error": "Invalid webhook secret"})
                return

            decision = active_desk.process_packet(packet)
            self._send_json(
                HTTPStatus.OK,
                {
                    "ok": True,
                    "action": decision.action,
                    "symbol": decision.symbol,
                    "confidence": decision.confidence,
                    "reason": decision.reason,
                    "source": decision.source,
                    "equity": active_desk.equity,
                },
            )

    return ThreadingHTTPServer((host, port), WebhookHandler)


def main() -> None:
    parser = argparse.ArgumentParser(description="Claude Opus 5.6 TradingView Webhook Listener")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8787)
    parser.add_argument("--state", default="desk_state.json")
    parser.add_argument("--use-anthropic-api", action="store_true")
    args = parser.parse_args()

    secret = os.environ.get("OPUS_WEBHOOK_SECRET", "")
    desk = OpusTradingDesk(
        DeskConfig(
            state_path=args.state,
            use_anthropic_api=args.use_anthropic_api,
        )
    )
    server = create_server(args.host, args.port, desk=desk, webhook_secret=secret)
    print(f"Claude Opus 5.6 Desk listening on http://{args.host}:{args.port}/webhook (paper mode)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Claude Opus 5.6 Desk.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
