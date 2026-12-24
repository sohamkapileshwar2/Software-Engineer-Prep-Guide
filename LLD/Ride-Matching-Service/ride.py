import threading
from enum import Enum

from exceptions import InvalidRideTransition

class RideStatus(Enum):
    CREATED = "CREATED"
    STARTED = "STARTED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"

class Ride:

    ALLOWED_TRANSITIONS = {
        RideStatus.CREATED : [RideStatus.STARTED, RideStatus.CANCELLED],
        RideStatus.STARTED : [RideStatus.COMPLETED],
        RideStatus.COMPLETED : [],
        RideStatus.CANCELLED : []
    }

    def __init__(self, id, source_loc, destination_loc, rider_id, driver_id):
        self.ride_id = id
        self.source_loc = source_loc # (lat, long)
        self.destination_loc = destination_loc # (lat, long)
        self.rider_id = rider_id
        self.driver_id = driver_id
        self.status = RideStatus.CREATED
        self._lock = threading.Lock()

    def update_status(self, status: RideStatus):

        with self._lock:

            if status not in self.ALLOWED_TRANSITIONS[self.status]:
                raise InvalidRideTransition(
                    f"Ride {self.ride_id} cannot go from {self.status.value} to {status.value}"
                )

            self.status = status
