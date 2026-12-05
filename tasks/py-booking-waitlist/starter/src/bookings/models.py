"""Courts, members, bookings and the events the notification job reads."""

from __future__ import annotations

from dataclasses import dataclass

from bookings.slots import Slot


@dataclass(frozen=True)
class Court:
    id: str
    kind: str


@dataclass(frozen=True)
class Member:
    id: str
    name: str
    tier: str


@dataclass(frozen=True)
class Booking:
    id: str
    member_id: str
    court_id: str
    slot: Slot


@dataclass(frozen=True)
class Event:
    """Something the notification job should tell a member about."""

    kind: str
    booking_id: str
    member_id: str
    detail: str = ""


class BookingError(Exception):
    """A request that breaks a booking rule. ``code`` is stable; the message is for people."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
