"""Claude Opus 5.6 Autonomous Trading Desk package."""

from .opus_desk import DeskConfig, DeskDecision, OpusTradingDesk, PaperPosition
from .packet_parser import PacketValidationError, SetupPacket, TradeUpdatePacket, parse_packet

__all__ = [
    "DeskConfig",
    "DeskDecision",
    "OpusTradingDesk",
    "PaperPosition",
    "PacketValidationError",
    "SetupPacket",
    "TradeUpdatePacket",
    "parse_packet",
]
