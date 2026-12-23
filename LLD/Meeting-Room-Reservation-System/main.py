import services
import repositories
import domain

import time
import threading

def main():
    print("Starting Meeting Room Scheduler")

    bookingRepo = repositories.BookingRepository()
    employeeRepo = repositories.EmployeeRepository()
    meetingRoomRepo = repositories.MeetingRoomRepository()

    employeeService = services.EmployeeService(employeeRepository=employeeRepo)
    meetingRoomService = services.MeetingRoomService(meetingRoomRepository=meetingRoomRepo, bookingRepository=bookingRepo)
    bookingService = services.BookingService(bookingRepository=bookingRepo, meetingRoomService=meetingRoomService, employeeService=employeeService)


    roomA = domain.MeetingRoom(id=1, name="Room A")
    roomB = domain.MeetingRoom(id=2, name="Room B")
    roomC = domain.MeetingRoom(id=3, name="Room C")
    meetingRoomService.createRoom(room=roomA)
    meetingRoomService.createRoom(room=roomB)
    meetingRoomService.createRoom(room=roomC)

    employeeA = domain.Employee(id=1, name="Employee A")
    employeeB = domain.Employee(id=2, name="Employee B")
    employeeC = domain.Employee(id=3, name="Employee C")
    employeeService.createEmployee(employee=employeeA)
    employeeService.createEmployee(employee=employeeB)
    employeeService.createEmployee(employee=employeeC)

    print("Starting Meeting Room Demo - 3 Employees, 3 Rooms")

    now = time.time()
    start = now + 100
    end = now + 500
    booking1 = bookingService.bookRoom(employeeId=employeeA.id, roomId=roomA.id, start=start, end=end)

    if booking1:
        print(f"Booking created: {booking1.id} by {booking1.created_by.name} from {booking1.time_slot.start} to {booking1.time_slot.end}")


    booking2 = bookingService.bookRoom(employeeId=employeeB.id, roomId=roomA.id, start= now + 200, end= now + 700)
    if not booking2:
        print(f"Booking rejected for room {roomA.id} from start {now + 200} to end {now + 700}")
    

    start = now + 150
    end = now + 200
    booking3 = bookingService.bookRoom(employeeId=employeeC.id, roomId=roomB.id, start=start, end=end)

    if booking3:
        print(f"Booking created: {booking3.id} by {booking3.created_by.name} from {booking3.time_slot.start} to {booking3.time_slot.end}")


    
    print("\n===== Concurrent Booking Test =====")

    concurrent_start = now + 1000
    concurrent_end = now + 2000


    def try_booking(employee):
        booking = bookingService.bookRoom(
            employeeId=employee.id,
            roomId=roomC.id,
            start=concurrent_start,
            end=concurrent_end,
        )

        if booking:
            print(
                f"[{threading.current_thread().name}] SUCCESS: "
                f"Booking {booking.id} created by Employee {employee.id}"
            )
        else:
            print(
                f"[{threading.current_thread().name}] FAILED: "
                f"Employee {employee.id} could not book Room {roomC.id}"
            )


    t1 = threading.Thread(target=try_booking, args=(employeeA,), name="Thread-1")
    t2 = threading.Thread(target=try_booking, args=(employeeB,), name="Thread-2")

    t1.start()
    t2.start()

    t1.join()
    t2.join()

    print("===== Concurrent Test Complete =====")


if __name__ == "__main__":
    main()
