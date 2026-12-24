import threading
from enum import Enum

class DriverStatus(Enum):
    AVAILABLE = "AVAILABLE"
    OCCUPIED = "OCCUPIED"
    OFFLINE = "OFFLINE"

class Driver:

    def __init__(self, id, name, lat, long, rating):
        self.id = id
        self.name = name
        self.status = DriverStatus.AVAILABLE
        self.lat = lat
        self.long = long
        self.rating = rating
        self._lock = threading.Lock()

    def go_offline(self) -> bool:
        with self._lock:
            if self.status == DriverStatus.AVAILABLE:
                self.status = DriverStatus.OFFLINE
                return True

        return False

    def go_online(self) -> bool:
        with self._lock:
            if self.status == DriverStatus.OFFLINE:
                self.status = DriverStatus.AVAILABLE
                return True

        return False

    def change_location(self, new_lat, new_long):
        with self._lock:
            self.lat = new_lat
            self.long = new_long

    def get_location(self):
        with self._lock:
            return (self.lat, self.long)

    def try_reserve(self) -> bool:
        with self._lock:
            if self.status == DriverStatus.AVAILABLE:
                self.status = DriverStatus.OCCUPIED
                return True

        return False

    def release(self) -> bool:
        with self._lock:
            if self.status == DriverStatus.OCCUPIED:
                self.status = DriverStatus.AVAILABLE
                return True

        return False
