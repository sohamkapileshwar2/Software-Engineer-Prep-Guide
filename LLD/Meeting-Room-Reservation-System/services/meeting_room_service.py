from repositories.meeting_room_repository import MeetingRoomRepository
from repositories.booking_repository import BookingRepository

from domain.meeting_room import MeetingRoom
from domain.time_slot import TimeSlotABC, SimpleTimeSlot
from domain.booking import BookingStatus

from threading import Lock

_map_lock = Lock()

# Service Layer for MeetingRoom

class MeetingRoomService:

    def __init__(self, meetingRoomRepository: MeetingRoomRepository, bookingRepository: BookingRepository):
        self.meetingRoomRepository = meetingRoomRepository
        self.bookingRepository = bookingRepository
        self.roomLock = {}

    def createRoom(self, room: MeetingRoom):
        with _map_lock:
            self.roomLock[room.id] = Lock()
            
        return self.meetingRoomRepository.addRoom(room)

    def getRoomById(self, roomId):
        return self.meetingRoomRepository.getRoom(roomId)

    def getAvailableRooms(self, start, end):
        
        timeSlot = SimpleTimeSlot(start=start, end=end)
        availableRooms = []

        for room in self.meetingRoomRepository.getAllRooms:
            if self.isRoomAvailable(room.id, timeSlot=timeSlot):
                availableRooms.append(room)
        
        return availableRooms


    def isRoomAvailable(self, roomId, timeSlot: TimeSlotABC):
        
        bookings = self.bookingRepository.getBookingByRoom(roomId=roomId)

        for booking in bookings:
            if booking.status == BookingStatus.active and booking.time_slot.overlap(timeSlot):
                return False
        
        return True
        

    def getRoomLock(self, roomId):
        return self.roomLock[roomId]

            
        

    

