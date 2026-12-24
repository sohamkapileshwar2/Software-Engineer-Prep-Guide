import threading

from rider import Rider
from driver import Driver, DriverStatus
from ride import Ride, RideStatus
from driver_selector import GetDriverAttributes
from exceptions import (
    RiderNotFound,
    DriverNotFound,
    RideNotFound,
    NoDriverAvailable,
    InvalidDriverTransition,
)

class RideService:

    def __init__(self, driver_selector):
        self.riders = {}
        self.drivers = {}
        self.rides = {}

        self.driver_selector = driver_selector

        # Guards ride id generation and insertion into self.rides
        self._rides_lock = threading.Lock()
        self._next_ride_id = 0

    def add_rider(self, id, name):
        if id not in self.riders:
            rider = Rider(id, name)
            self.riders[id] = rider

    def add_driver(self, id, name, lat, long):
        if id not in self.drivers:
            driver = Driver(id, name, lat, long, 3)
            self.drivers[id] = driver

    def update_location(self, driver_id, lat, long):
        driver = self._get_driver(driver_id)
        driver.change_location(lat, long)

    def go_offline(self, driver_id):
        driver = self._get_driver(driver_id)
        if not driver.go_offline():
            raise InvalidDriverTransition(f"Driver {driver_id} cannot go offline from {driver.status.value}")

    def go_online(self, driver_id):
        driver = self._get_driver(driver_id)
        if not driver.go_online():
            raise InvalidDriverTransition(f"Driver {driver_id} cannot go online from {driver.status.value}")

    def get_ride(self, rider_id, start_location, end_location) -> int:
        if rider_id not in self.riders:
            raise RiderNotFound(f"Rider {rider_id} does not exist")

        while True:
            # Copy so drivers added by other threads don't break the iteration
            available_drivers = [driver for driver in list(self.drivers.values()) if driver.status == DriverStatus.AVAILABLE]
            selected_driver = self._find_driver(available_drivers, start_location, end_location)

            if not selected_driver:
                raise NoDriverAvailable(f"No driver available for rider {rider_id}")

            # Another thread may have reserved this driver after selection; pick again if so
            if selected_driver.try_reserve():
                return self._create_ride(rider_id, start_location, end_location, selected_driver.id)

    def start_ride(self, ride_id):
        self._get_ride(ride_id).update_status(RideStatus.STARTED)

    def complete_ride(self, ride_id):
        ride = self._get_ride(ride_id)
        ride.update_status(RideStatus.COMPLETED)
        self.drivers[ride.driver_id].release()

    def cancel_ride(self, ride_id):
        ride = self._get_ride(ride_id)
        ride.update_status(RideStatus.CANCELLED)
        self.drivers[ride.driver_id].release()

    def _create_ride(self, rider_id, start_location, end_location, driver_id) -> int:
        with self._rides_lock:
            ride_id = self._next_ride_id
            self._next_ride_id += 1
            self.rides[ride_id] = Ride(ride_id, start_location, end_location, rider_id, driver_id)
            return ride_id

    def _find_driver(self, available_drivers, start_location, end_location):
        return self.driver_selector.get_driver(GetDriverAttributes(
            drivers=available_drivers,
            source=start_location,
            destination=end_location
        ))

    def _get_driver(self, driver_id) -> Driver:
        if driver_id not in self.drivers:
            raise DriverNotFound(f"Driver {driver_id} does not exist")
        return self.drivers[driver_id]

    def _get_ride(self, ride_id) -> Ride:
        if ride_id not in self.rides:
            raise RideNotFound(f"Ride {ride_id} does not exist")
        return self.rides[ride_id]
