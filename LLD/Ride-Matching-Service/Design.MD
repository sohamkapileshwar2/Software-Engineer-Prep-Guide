# Requirements

- System will contain a set of drivers and riders
- Riders can request a ride from location A to B
- Drivers can be online/offline
- Online available driver will be assigned to a rider requesting a ride. Algorithm can be based on proximity, rating, vehicle
- Driver will be occupied until ride is done. Once done, driver would be available again
- Driver is auto-assigned, no accept/reject step
- If no driver is available, fail immediately
- Rider can have multiple active rides (one-ride-per-rider is not enforced)
- Rider can cancel only before the ride starts
- Single process, in memory, multiple threads

Out of scope: payments, maps/routing, authentication, vehicle type (for now)

# Entities

Rider
- id
- name

Driver
Concurrency Edge case - Driver going offline when we are assigning a ride. Solved by a per-driver lock: try_reserve and go_offline both check and change status under it, so only one wins

- id
- name
- lat, long
- rating
- status : AVAILABLE | OCCUPIED | OFFLINE

Allowed transitions
- OFFLINE -> AVAILABLE (go_online)
- AVAILABLE -> OCCUPIED (ride assigned)
- OCCUPIED -> AVAILABLE (ride completed/cancelled)
- AVAILABLE -> OFFLINE (go_offline)

Ride

- ride_number
- driver_id
- rider_id
- source_loc
- destination_loc
- estimated_time
- status : CREATED | STARTED | COMPLETED | CANCELLED
- update_status(status) => Validates the transition under a per-ride lock and raises InvalidRideTransition if it is not allowed

Allowed transitions
- CREATED -> STARTED
- CREATED -> CANCELLED
- STARTED -> COMPLETED

RideService

Two concurrent threads should not get the same driver. Driver selection runs without a lock; the chosen driver is then reserved atomically (AVAILABLE -> OCCUPIED) under its own lock. If another thread reserved it first, selection runs again

- riders => hashmap of rider_id : Rider object
- drivers => hashmap of driver_id : Driver object
- rides => hashmap of ride_id : Ride object
- driver_selector_strategy : DriverSelector
- rides_lock : guards ride id generation and insertion into rides, so two threads never get the same ride id
- get_ride(rider_id, source, destination) => Assigns a driver based on selector strategy and returns the ride id. Raises RiderNotFound for an unknown rider and NoDriverAvailable if no driver is found
- _find_driver(available_drivers, source, destination) => Uses the driver selector strategy on a copy of the AVAILABLE drivers and returns the driver
- start_ride(ride_id) => Mark the ride started (ride lock)
- complete_ride(ride_id) => Mark the ride completed, then release the driver. Only one caller can win the ride transition, so the driver is released once
- cancel_ride(ride_id) => Mark the ride cancelled (only from CREATED), then release the driver
- go_online(driver_id) => Mark the driver AVAILABLE only if OFFLINE (driver lock)
- go_offline(driver_id) => Mark the driver OFFLINE. Reject if OCCUPIED (driver lock)
- update_location(driver_id, lat, long) => Updates lat and long together under the driver lock

Errors: RiderNotFound, DriverNotFound, RideNotFound, NoDriverAvailable, InvalidDriverTransition, InvalidRideTransition (exceptions.py)


DriverSelector - Interface
Strategies - ProximityBasedSelector, RatingBasedSelector
- get_driver(attributes) : Create a typed dto class to pass in to getDriver since the list of input arguments can keep growing. And we can keep adding optional arguments to it in future for other selector classes.


# Flow & Relationships

- Rider, Driver and Ride are independent entities
- RideService: Stores rider, driver and rides. Orchestrates the finding driver through a selection strategy and creating a ride object for the same. Association with DriverSelector
- DriverSelector: Interface. Can have multiple implementations/strategies

Flow
- Client calls get_ride with rider details
- RideService validates the rider and uses the selector to find the right driver who is AVAILABLE
- RideService would be responsible for passing only available drivers to DriverSelector
- Once found, RideService reserves the driver under the driver's lock (retrying selection if it was taken), then creates the ride under rides_lock and returns the ride id
- RideService would be called for marking the ride completed and releasing the driver

# Improvement (mention after coding)

- Location buckets can speed up the search by checking fewer drivers. Need to check neighbouring buckets as well