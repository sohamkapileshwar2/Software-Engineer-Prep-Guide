from abc import ABC, abstractmethod
import time


class TimeSlotABC(ABC):

    @abstractmethod
    def overlap(self, other_timeslot: "TimeSlotABC") -> bool:
        pass

# Concrete classes for TimeSlot

class SimpleTimeSlot(TimeSlotABC):

    def __init__(self, start, end):
        self.id = id
        self.start = start
        self.end = end
    
    def overlap(self, other_timeslot: TimeSlotABC) -> bool:
        
        if self.end > other_timeslot.start or self.start < other_timeslot.end:
            return True

        return False