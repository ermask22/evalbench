"""Front-desk command line: ``python -m bookings [--state FILE] COMMAND ...``."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from bookings.models import BookingError
from bookings.service import BookingService
from bookings.slots import format_time
from bookings.store import load_state, save_state


def print_agenda(service: BookingService, day: str) -> None:
    print(day)
    for booking in service.bookings_on(day):
        name = service.members[booking.member_id].name
        slot = f"{format_time(booking.slot.start)}-{format_time(booking.slot.end)}"
        print(f"  {booking.court_id}  {slot}  {name} ({booking.id})")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bookings", description=__doc__)
    parser.add_argument("--state", type=Path, default=Path("data/centre.json"))
    commands = parser.add_subparsers(dest="command", required=True)
    agenda = commands.add_parser("agenda", help="bookings of one day")
    agenda.add_argument("day")
    book = commands.add_parser("book", help="book a court")
    for name in ("member", "court", "day", "start", "end"):
        book.add_argument(name)
    cancel = commands.add_parser("cancel", help="cancel a booking")
    cancel.add_argument("booking")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    service = load_state(args.state)
    try:
        if args.command == "agenda":
            print_agenda(service, args.day)
            return 0
        if args.command == "book":
            booking = service.book(args.member, args.court, args.day, args.start, args.end)
            print(f"booked {booking.id}: {booking.court_id} {booking.slot}")
        elif args.command == "cancel":
            booking = service.cancel(args.booking)
            print(f"cancelled {booking.id}: {booking.court_id} {booking.slot}")
    except BookingError as exc:
        print(f"error ({exc.code}): {exc}", file=sys.stderr)
        return 1
    save_state(service, args.state)
    return 0
