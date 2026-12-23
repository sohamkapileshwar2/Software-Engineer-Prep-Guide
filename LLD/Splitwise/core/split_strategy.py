from abc import ABC, abstractmethod
from typing import Dict, List

# Split Strategy Interface
class SplitStrategy(ABC):

    def __init__(self, amount):
        self.amount = amount
    
    def getAmount(self):
        return self.amount
    
    @abstractmethod
    def getSplit(self) -> Dict[int, float]:
        # Returns the payee map / split map
        pass

class EqualSplit(SplitStrategy):

    def __init__(self, amount, participants: List[int], round_up_user_id: int):
        super().__init__(amount)
        self.participants = participants
        self.round_up_user_id = round_up_user_id
    
    def getSplit(self) -> Dict[int, float]:
        
        split_amount = round(self.amount / len(self.participants), 2)
        diff = round(self.amount - (len(self.participants) * split_amount), 2)
        shares = {}

        for user_id in self.participants:
            shares[user_id] = split_amount
        
        shares[self.round_up_user_id] = round(shares[self.round_up_user_id] + diff, 2)
        return shares
    
class ExactSplit(SplitStrategy):

    def __init__(self, amount, shares: Dict[int, float]):
        super().__init__(amount)
        self.shares = shares
    
    def getSplit(self) -> Dict[int, float]:
        total = 0
        for _, amt in self.shares.items():
            total = round(total + amt, 2)
        
        if total != round(self.amount, 2):
            print("Invalid Exact Split")
            return {}

        return self.shares
        

class PercentageSplit(SplitStrategy):

    def __init__(self, amount, percentages: Dict[int, int], round_up_user_id: int):
        super().__init__(amount)
        self.percentages = percentages
        self.round_up_user_id = round_up_user_id
    
    def getSplit(self) -> Dict[int, float]:
        
        shares = {}
        total = 0
        for user_id, percentage in self.percentages.items():
            shares[user_id] = round(self.amount * percentage / 100, 2)
            total = round(total + shares[user_id], 2)
        
        diff = round(self.amount - total, 2)
        shares[self.round_up_user_id] = round(shares[self.round_up_user_id] + diff, 2)

        return shares