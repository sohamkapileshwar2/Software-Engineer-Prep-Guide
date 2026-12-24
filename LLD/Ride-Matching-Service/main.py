from ride_service import RideService
from driver import DriverStatus
from ride import RideStatus
from driver_selector import ProximityBasedSelector
from exceptions import NoDriverAvailable


def print_drivers(service):
    for driver in service.drivers.values():
        print(f"Driver id={driver.id}, name={driver.name}, location=({driver.lat}, {driver.long}), status={driver.status.value}")


def request_ride(service, rider_id, source, destination):
    print(f"Rider {rider_id} requests a ride from {source} to {destination}")
    try:
        ride_id = service.get_ride(rider_id, source, destination)
    except NoDriverAvailable:
        print(f"No drivers available for rider {rider_id}")
        return None

    ride = service.rides[ride_id]
    driver = service.drivers[ride.driver_id]
    print(f"Ride created: ride_id={ride.ride_id}, rider_id={ride.rider_id}, driver_id={ride.driver_id}, source={ride.source_loc}, destination={ride.destination_loc}, status={ride.status.value}")
    print(f"Assigned driver: name={driver.name}, location=({driver.lat}, {driver.long}), status={driver.status.value}")
    return ride_id


def move_driver(service, driver_id, lat, long):
    service.update_location(driver_id, lat, long)
    driver = service.drivers[driver_id]
    print(f"Driver {driver_id} moved to location=({driver.lat}, {driver.long})")


if __name__ == "__main__":
    print("Running Ride Matching Service")

    service = RideService(ProximityBasedSelector())
    source = (-1, 0)
    destination = (100, 100)

    print("\n--- Adding drivers ---")
    service.add_driver(1, "Driver 1", 0, 0)
    service.add_driver(2, "Driver 2", 1, 1)
    service.add_driver(3, "Driver 3", 5, 12)
    print_drivers(service)

    print("\n--- Adding riders ---")
    for rider_id in range(1, 7):
        service.add_rider(rider_id, f"Rider {rider_id}")
    for rider in service.riders.values():
        print(f"Rider id={rider.id}, name={rider.name}")

    print("\n=== Test 1: Rider 1 gets nearest driver (expected Driver 1) ===")
    ride_id = request_ride(service, 1, source, destination)
    ride = service.rides[ride_id]
    driver = service.drivers[ride.driver_id]
    assert ride.driver_id == 1

    service.start_ride(ride_id=ride_id)
    print(f"Ride started: ride_id={ride.ride_id}, status={ride.status.value}")
    assert ride.status == RideStatus.STARTED

    service.complete_ride(ride_id=ride_id)
    print(f"Ride completed: ride_id={ride.ride_id}, status={ride.status.value}")
    print(f"Driver after ride: name={driver.name}, status={driver.status.value}")
    assert ride.status == RideStatus.COMPLETED
    assert driver.status == DriverStatus.AVAILABLE

    print("\n=== Test 2: Move Driver 1 away, same route (expected Driver 2) ===")
    move_driver(service, 1, 4, 4)
    ride_2 = request_ride(service, 2, source, destination)
    assert service.rides[ride_2].driver_id == 2

    print("\n=== Test 3: Occupy all drivers with two more rides ===")
    # Driver 3 at (5, 12) is 18 away from source, beyond the selector's MAX_DISTANCE of 10,
    # so move it into range first or it can never be assigned.
    move_driver(service, 3, 2, 2)
    ride_3 = request_ride(service, 3, source, destination)
    ride_4 = request_ride(service, 4, source, destination)
    print_drivers(service)
    assert service.rides[ride_3].driver_id == 3
    assert service.rides[ride_4].driver_id == 1
    assert all(d.status == DriverStatus.OCCUPIED for d in service.drivers.values())

    print("\n=== Test 4: All drivers occupied (expected no drivers available) ===")
    assert request_ride(service, 5, source, destination) is None

    print("\n=== Test 5: Free one driver, request from a far source (expected no drivers available) ===")
    freed_ride = service.rides[ride_4]
    service.start_ride(ride_id=ride_4)
    service.complete_ride(ride_id=ride_4)
    print(f"Ride completed: ride_id={ride_4}, status={freed_ride.status.value}")
    print_drivers(service)
    assert service.drivers[freed_ride.driver_id].status == DriverStatus.AVAILABLE

    far_source = (200, 200)
    assert request_ride(service, 5, far_source, destination) is None

    print("\n=== Test 6: Move freed driver near the far source (expected ride assigned) ===")
    move_driver(service, freed_ride.driver_id, 199, 199)
    ride_6 = request_ride(service, 5, far_source, destination)
    print_drivers(service)
    assert service.rides[ride_6].driver_id == freed_ride.driver_id

    print("\n=== Test 7: Cancel a ride before it starts (expected driver freed and reassigned) ===")
    service.cancel_ride(ride_id=ride_6)
    cancelled_driver = service.drivers[service.rides[ride_6].driver_id]
    print(f"Ride cancelled: ride_id={ride_6}, status={service.rides[ride_6].status.value}")
    print(f"Driver after cancel: name={cancelled_driver.name}, status={cancelled_driver.status.value}")
    assert service.rides[ride_6].status == RideStatus.CANCELLED
    assert cancelled_driver.status == DriverStatus.AVAILABLE

    ride_7 = request_ride(service, 6, far_source, destination)
    assert service.rides[ride_7].driver_id == cancelled_driver.id

    print("\nAll demo checks passed")
