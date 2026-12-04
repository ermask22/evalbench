"""Booking rules for the sports centre's courts."""

from __future__ import annotations

from collections.abc import Iterable

from reservas.models import Booking, BookingError, Court, Event, Member
from reservas.slots import Slot, parse_time

OPENING = parse_time("08:00")
CLOSING = parse_time("22:00")
STEP_MINUTES = 30
MAX_BOOKING_MINUTES = 120
WEEKLY_QUOTA_MINUTES = {"standard": 240, "premium": 480}


class BookingService:
    def __init__(
        self,
        courts: Iterable[Court],
        members: Iterable[Member],
        bookings: Iterable[Booking] = (),
        next_booking: int = 1,
    ) -> None:
        self.courts = {court.id: court for court in courts}
        self.members = {member.id: member for member in members}
        self.bookings = {booking.id: booking for booking in bookings}
        self.next_booking = next_booking
        self.events: list[Event] = []

    def bookings_on(self, day: str) -> list[Booking]:
        found = [b for b in self.bookings.values() if b.slot.day == day]
        return sorted(found, key=lambda b: (b.court_id, b.slot.start))

    def bookings_for(self, member_id: str) -> list[Booking]:
        return sorted((b for b in self.bookings.values() if b.member_id == member_id), key=lambda b: b.slot)

    def minutes_booked(self, member_id: str, week: tuple[int, int]) -> int:
        return sum(b.slot.minutes for b in self.bookings_for(member_id) if b.slot.week == week)

    def court_is_free(self, court_id: str, slot: Slot) -> bool:
        return not any(b.court_id == court_id and b.slot.overlaps(slot) for b in self.bookings.values())

    def book(self, member_id: str, court_id: str, day: str, start: str, end: str) -> Booking:
        slot = self._slot(day, start, end)
        member = self._member(member_id)
        court = self.courts.get(court_id)
        if court is None:
            raise BookingError("unknown_court", f"there is no court {court_id}")
        self._check_can_book(member, court, slot)
        booking = Booking(f"B-{self.next_booking:04d}", member.id, court.id, slot)
        self.next_booking += 1
        self.bookings[booking.id] = booking
        self.events.append(Event("booked", booking.id, member.id, f"{court.id} {slot}"))
        return booking

    def cancel(self, booking_id: str) -> Booking:
        booking = self.bookings.pop(booking_id, None)
        if booking is None:
            raise BookingError("unknown_booking", f"there is no booking {booking_id}")
        detail = f"{booking.court_id} {booking.slot}"
        self.events.append(Event("cancelled", booking.id, booking.member_id, detail))
        return booking

    def _member(self, member_id: str) -> Member:
        member = self.members.get(member_id)
        if member is None:
            raise BookingError("unknown_member", f"there is no member {member_id}")
        return member

    def _slot(self, day: str, start: str, end: str) -> Slot:
        try:
            slot = Slot.parse(day, start, end)
        except ValueError as exc:
            raise BookingError("invalid_slot", str(exc)) from exc
        if slot.start < OPENING or slot.end > CLOSING:
            raise BookingError("closed", "the centre is open from 08:00 to 22:00")
        if slot.start % STEP_MINUTES or slot.end % STEP_MINUTES:
            raise BookingError("granularity", "bookings start and end on the hour or half hour")
        if slot.minutes > MAX_BOOKING_MINUTES:
            raise BookingError("too_long", "a booking lasts at most two hours")
        return slot

    def _check_can_book(self, member: Member, court: Court, slot: Slot) -> None:
        if not self.court_is_free(court.id, slot):
            raise BookingError("court_busy", f"{court.id} is already booked during {slot}")
        if any(b.slot.overlaps(slot) for b in self.bookings_for(member.id)):
            raise BookingError("member_busy", f"{member.name} already has a booking during {slot}")
        quota = WEEKLY_QUOTA_MINUTES[member.tier]
        if self.minutes_booked(member.id, slot.week) + slot.minutes > quota:
            raise BookingError("quota", f"{member.name} would exceed the weekly {quota // 60} hours")
