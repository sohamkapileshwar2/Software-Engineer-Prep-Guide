from domain.time_slot import TimeSlotABC
from domain.employee import Employee
from domain.meeting_room import MeetingRoom

from enum import Enum
from itertools import count

id_generator = count(start=1)

class BookingStatus(Enum):
    active = "ACTIVE"
    cancelled = "CANCELLED"
    completed = "COMPLETED"

# Concrete class for Booking

class Booking:

    def __init__(self, created_by: Employee, time_slot: TimeSlotABC, room: MeetingRoom, status: BookingStatus):
        self.id = next(id_generator)
        self.created_by = created_by
        self.time_slot = time_slot
        self.room = room
        self.status = status