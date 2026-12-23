from typing import Dict, Optional

class Expense:

    def __init__(self, id, amount, description, payer_id, payee_map: Dict[int, float]):
        self.id = id
        self.amount = amount
        self.description = description
        self.payer_id = payer_id
        self.payee_map = payee_map
    

class ExpenseFactory:

    def __init__(self):
        pass
    
    def create(self, id, amount, description, payer_id, payee_map) -> Optional[Expense]:
        if amount <= 0:
            return None
        
        if payer_id is None:
            return None
        
        if (payee_map is None) or (not payee_map):
            return None
        
        total = 0
        for _, val in payee_map.items():
            total = round(total + val, 2)
        
        
        if total != round(amount, 2):
            return None
        
        expense = Expense(id, amount, description, payer_id, payee_map)
        return expense
