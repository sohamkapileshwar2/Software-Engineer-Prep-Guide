import threading
from typing import Dict, Set, List

class Txn:
    def __init__(self, user1, user2, amount):
        '''
        Indicates a transaction from user1 to user2
        '''
        self.user1 = user1
        self.user2 = user2
        self.amount = amount

class BalanceSheet:
    
    def __init__(self):
        '''
        userB owes userA 100
        userA owes userC 50
        netBalance :
         {
            userA: {
                userB : 100.00,
                userC : -50.00
            }           
         }
        '''
        self.netBalance : Dict[int, Dict[int, float]] = {}
        self.users : Set[int] = set()
        # Guards balance reads/updates only (not user add/remove).
        self._lock = threading.Lock()
    
    def add_user(self, user_id: int):

        if user_id in self.users:
            return None
        
        for k, v in self.netBalance.items():
            v[user_id] = 0
        
        new_user_entry = {}
        for uId in self.users:
            new_user_entry[uId] = 0
        
        self.netBalance[user_id] = new_user_entry
        self.users.add(user_id)
    
    def can_remove_user(self, user_id: int):
        can_remove = True
        for k, v in self.netBalance[user_id].items():
            if round(v, 2) != 0:
                can_remove = False
                break
        
        return can_remove
    
    def remove_user(self, user_id: int) -> bool:
        if not self.can_remove_user(user_id):
            return False
        
        del self.netBalance[user_id]
        for k, _ in self.netBalance.items():
            del self.netBalance[k][user_id]

        return True
    
    def update_balance(self, txns: List[Txn]) -> bool:

        # All txns of one expense are validated and applied atomically.
        with self._lock:
            for txn in txns:
                if txn.user1 not in self.users or txn.user2 not in self.users:
                    return False
                
            for txn in txns:
                a = txn.user1
                b = txn.user2
                if txn.user1 == txn.user2:
                    continue

                self.netBalance[a][b] = round(self.netBalance[a][b] + txn.amount, 2)
                self.netBalance[b][a] = round(self.netBalance[b][a] - txn.amount, 2)
            
            return True
    
    def get_balance(self, user_id: int):
        
        with self._lock:
            if user_id in self.netBalance:
                return dict(self.netBalance[user_id])
    

        
