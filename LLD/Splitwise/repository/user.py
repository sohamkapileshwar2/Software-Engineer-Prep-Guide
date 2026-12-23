from typing import Optional, Dict, List
from core.user import User

class UserRepository:

    def __init__(self):
        self.users = {}
    
    def addUser(self, user: User):
        
        if user.id not in self.users:
            self.users[user.id] = user
    
    def getUserById(self, user_id: int) -> Optional[User]:

        if user_id in self.users:
            return self.users[user_id]
            
        return None
    
    def getUsersByIDs(self, user_ids: List[int]) -> Dict[int, Optional[User]]:

        userMap = {}
        for user_id in user_ids:
            userMap[user_id] = self.users.get(user_id)
        
        return userMap
