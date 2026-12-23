from typing import Optional, Dict, List
from core.expense import Expense

class ExpenseRepository:

    def __init__(self):
        self.expenses = {}
    
    def addExpense(self, expense: Expense):
        
        if expense.id not in self.expenses:
            self.expenses[expense.id] = expense
    
    def getExpenseById(self, expense_id: int) -> Optional[Expense]:

        if expense_id in self.expenses:
            return self.expenses[expense_id]
            
        return None
    
