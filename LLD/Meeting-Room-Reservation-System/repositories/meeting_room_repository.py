from domain.meeting_room import MeetingRoom
from typing import Optional

# Storage for Meeting Room Repository

class MeetingRoomRepository:

    def __init__(self):
        self.rooms = []

    def addRoom(self, room: MeetingRoom):
        self.rooms.append(room)
        return room

    def getRoom(self, roomId) -> Optional[MeetingRoom]:
        
        for room in self.rooms:
            if room.id == roomId:
                return room
        
        return None

    def getAllRooms(self) -> list[MeetingRoom]:
        return self.rooms
    
        


