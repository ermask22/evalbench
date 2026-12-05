"""Load and save the service state as JSON."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bookings.models import Booking, Court, Member
from bookings.service import BookingService
from bookings.slots import Slot, format_time


def load_state(path: Path) -> BookingService:
    data = json.loads(path.read_text(encoding="utf-8"))
    return BookingService(
        courts=[Court(c["id"], c["kind"]) for c in data["courts"]],
        members=[Member(m["id"], m["name"], m["tier"]) for m in data["members"]],
        bookings=[
            Booking(b["id"], b["member"], b["court"], Slot.parse(b["day"], b["start"], b["end"]))
            for b in data["bookings"]
        ],
        next_booking=data["next_booking"],
    )


def save_state(service: BookingService, path: Path) -> None:
    data: dict[str, Any] = {
        "courts": [{"id": c.id, "kind": c.kind} for c in service.courts.values()],
        "members": [{"id": m.id, "name": m.name, "tier": m.tier} for m in service.members.values()],
        "bookings": [
            {
                "id": b.id,
                "member": b.member_id,
                "court": b.court_id,
                "day": b.slot.day,
                "start": format_time(b.slot.start),
                "end": format_time(b.slot.end),
            }
            for b in sorted(service.bookings.values(), key=lambda b: b.id)
        ],
        "next_booking": service.next_booking,
    }
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
