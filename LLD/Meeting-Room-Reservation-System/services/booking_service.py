from repositories.booking_repository import BookingRepository

from services.meeting_room_service import MeetingRoomService
from services.employee_service import EmployeeService

from domain.booking import Booking, BookingStatus
from domain.time_slot import SimpleTimeSlot

import time

# Service Layer for Bookings

class BookingService:

    def __init__(self, bookingRepository: BookingRepository, meetingRoomService: MeetingRoomService, employeeService: EmployeeService):
        self.bookingRepository = bookingRepository
        self.meetingRoomService = meetingRoomService
        self.employeeService = employeeService

    def createBooking(self, booking: Booking):
        return self.bookingRepository.addBooking(booking)
    
    def bookRoom(self, employeeId, roomId, start, end):

        room = self.meetingRoomService.getRoomById(roomId)
        employee = self.employeeService.getEmployeeById(employeeId)

        if not room or not employee:
            print("Room / Employee does not exist")
            return False

        timeslot = SimpleTimeSlot(start=start, end=end)

        roomLock = self.meetingRoomService.getRoomLock(roomId=roomId)

        with roomLock:
            if not self.meetingRoomService.isRoomAvailable(roomId=roomId, timeSlot=timeslot):
                return None

            time.sleep(1)

            new_booking = Booking(created_by=employee, time_slot=timeslot, room=room, status=BookingStatus.active)
            return self.createBooking(new_booking)


    def cancelBooking(self, booking: Booking):
        
        if booking.status == BookingStatus.active:
            booking.status = BookingStatus.cancelled
            return True

        return False

    def getBookingByRoom(self, roomId):
        return self.bookingRepository.getBookingByRoom(roomId)

    def getBookingByEmployee(self, employeeId):
        return self.bookingRepository.getBookingByEmployee(employeeId)

    def getBookingById(self, bookingId):
        return self.bookingRepository.getBookingById(bookingId=bookingId)
