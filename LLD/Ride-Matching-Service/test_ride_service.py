import threading
import unittest

from ride_service import RideService
from driver import DriverStatus
from ride import RideStatus
from driver_selector import ProximityBasedSelector
from exceptions import (
    RiderNotFound,
    DriverNotFound,
    RideNotFound,
    NoDriverAvailable,
    InvalidDriverTransition,
    InvalidRideTransition,
)

SOURCE = (0, 0)
DESTINATION = (100, 100)


class RideServiceTest(unittest.TestCase):

    def setUp(self):
        self.service = RideService(ProximityBasedSelector())
        self.service.add_rider(1, "Rider 1")
        self.service.add_rider(2, "Rider 2")

    def test_assigns_nearest_driver(self):
        self.service.add_driver(1, "Far", 5, 0)
        self.service.add_driver(2, "Near", 1, 0)
        self.service.add_driver(3, "Middle", 3, 0)

        ride_id = self.service.get_ride(1, SOURCE, DESTINATION)

        self.assertEqual(self.service.rides[ride_id].driver_id, 2)
        self.assertEqual(self.service.drivers[2].status, DriverStatus.OCCUPIED)

    def test_driver_out_of_range_is_not_assigned(self):
        self.service.add_driver(1, "Driver 1", 50, 50)

        with self.assertRaises(NoDriverAvailable):
            self.service.get_ride(1, SOURCE, DESTINATION)

    def test_no_driver_available_when_all_occupied(self):
        self.service.add_driver(1, "Driver 1", 0, 0)
        self.service.get_ride(1, SOURCE, DESTINATION)

        with self.assertRaises(NoDriverAvailable):
            self.service.get_ride(2, SOURCE, DESTINATION)

    def test_complete_ride_frees_driver(self):
        self.service.add_driver(1, "Driver 1", 0, 0)
        ride_id = self.service.get_ride(1, SOURCE, DESTINATION)

        self.service.start_ride(ride_id)
        self.service.complete_ride(ride_id)

        self.assertEqual(self.service.rides[ride_id].status, RideStatus.COMPLETED)
        self.assertEqual(self.service.drivers[1].status, DriverStatus.AVAILABLE)

    def test_cancel_ride_frees_driver_for_next_rider(self):
        self.service.add_driver(1, "Driver 1", 0, 0)
        ride_id = self.service.get_ride(1, SOURCE, DESTINATION)

        self.service.cancel_ride(ride_id)
        next_ride_id = self.service.get_ride(2, SOURCE, DESTINATION)

        self.assertEqual(self.service.rides[ride_id].status, RideStatus.CANCELLED)
        self.assertEqual(self.service.rides[next_ride_id].driver_id, 1)

    def test_cannot_cancel_started_ride(self):
        self.service.add_driver(1, "Driver 1", 0, 0)
        ride_id = self.service.get_ride(1, SOURCE, DESTINATION)
        self.service.start_ride(ride_id)

        with self.assertRaises(InvalidRideTransition):
            self.service.cancel_ride(ride_id)
        self.assertEqual(self.service.drivers[1].status, DriverStatus.OCCUPIED)

    def test_cannot_complete_ride_twice(self):
        self.service.add_driver(1, "Driver 1", 0, 0)
        ride_id = self.service.get_ride(1, SOURCE, DESTINATION)
        self.service.start_ride(ride_id)
        self.service.complete_ride(ride_id)

        with self.assertRaises(InvalidRideTransition):
            self.service.complete_ride(ride_id)

    def test_cannot_complete_ride_before_start(self):
        self.service.add_driver(1, "Driver 1", 0, 0)
        ride_id = self.service.get_ride(1, SOURCE, DESTINATION)

        with self.assertRaises(InvalidRideTransition):
            self.service.complete_ride(ride_id)

    def test_unknown_ids_raise(self):
        with self.assertRaises(RiderNotFound):
            self.service.get_ride(99, SOURCE, DESTINATION)
        with self.assertRaises(DriverNotFound):
            self.service.update_location(99, 0, 0)
        with self.assertRaises(RideNotFound):
            self.service.start_ride(99)

    def test_offline_driver_is_not_assigned(self):
        self.service.add_driver(1, "Driver 1", 0, 0)
        self.service.go_offline(1)

        with self.assertRaises(NoDriverAvailable):
            self.service.get_ride(1, SOURCE, DESTINATION)

        self.service.go_online(1)
        ride_id = self.service.get_ride(1, SOURCE, DESTINATION)
        self.assertEqual(self.service.rides[ride_id].driver_id, 1)

    def test_occupied_driver_cannot_go_offline(self):
        self.service.add_driver(1, "Driver 1", 0, 0)
        self.service.get_ride(1, SOURCE, DESTINATION)

        with self.assertRaises(InvalidDriverTransition):
            self.service.go_offline(1)

    def test_concurrent_requests_get_unique_rides_and_drivers(self):
        thread_count = 16
        for i in range(thread_count):
            self.service.add_driver(i, f"Driver {i}", 0, 0)
            self.service.add_rider(100 + i, f"Rider {100 + i}")

        barrier = threading.Barrier(thread_count)
        ride_ids = []
        ride_ids_lock = threading.Lock()

        def request(rider_id):
            barrier.wait()
            ride_id = self.service.get_ride(rider_id, SOURCE, DESTINATION)
            with ride_ids_lock:
                ride_ids.append(ride_id)

        threads = [threading.Thread(target=request, args=(100 + i,)) for i in range(thread_count)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.assertEqual(len(set(ride_ids)), thread_count)
        self.assertEqual(len(self.service.rides), thread_count)
        driver_ids = {ride.driver_id for ride in self.service.rides.values()}
        self.assertEqual(len(driver_ids), thread_count)


if __name__ == "__main__":
    unittest.main()
