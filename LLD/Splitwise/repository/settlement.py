from typing import Optional, Dict, List
from core.settlement import Settlement

class SettlementRepository:

    def __init__(self):
        self.settlement = {}
    
    def addSettlement(self, settlement: Settlement):
        
        if settlement.id not in self.settlement:
            self.settlement[settlement.id] = settlement
    
    def getSettlementById(self, settlement_id: int) -> Optional[Settlement]:

        if settlement_id in self.settlement:
            return self.settlement[settlement_id]
            
        return None
    
