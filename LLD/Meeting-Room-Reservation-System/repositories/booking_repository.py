from domain.booking import Booking
from typing import Optional

# Storage for Booking Repository

class BookingRepository:

    def __init__(self):
        self.bookings = []
        self.bookings_by_user = {}
        self.bookings_by_room = {}

    def addBooking(self, booking: Booking):
        self.bookings.append(booking)

        if booking.created_by.id not in self.bookings_by_user:
            self.bookings_by_user[booking.created_by.id] = [booking]
        else:
            self.bookings_by_user[booking.created_by.id].append(booking)

        if booking.room.id not in self.bookings_by_room:
            self.bookings_by_room[booking.room.id] = [booking]
        else:
            self.bookings_by_room[booking.room.id].append(booking)
        
        return booking

    def getBookingById(self, bookingId) -> Optional[Booking]:
        
        for booking in self.bookings:
            if booking.id == bookingId:
                return booking
        
        return None
    
    def getBookingByRoom(self, roomId) -> Optional[list[Booking]]:
        
        if roomId in self.bookings_by_room:
            return self.bookings_by_room[roomId]
        
        return []
    
    def getBookingByEmployee(self, employeeId) -> Optional[list[Booking]]:
        
        if employeeId in self.bookings_by_user:
            return self.bookings_by_user[employeeId]
        
        return []


