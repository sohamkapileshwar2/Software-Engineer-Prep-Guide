from typing import Set

from core.balance_sheet import BalanceSheet
from core.expense import Expense

class Group:
    def __init__(self, name, id):
        self.id = id
        self.name = name
        self.participants : Set[int] = set() # List of User Ids
        self.expenses : Set[int] = set() # List of expense Ids
        self.settlements : Set[int] = set() # List of settlement Ids
        self._balance_sheet: BalanceSheet = BalanceSheet()
    
    @property
    def balance_sheet(self):
        return self._balance_sheet

    def __str__(self):
        return f"Group {self.name} with {len(self.participants)} participants"
    
    def add_participant(self, user_id: int) -> bool:
        '''
        Adds a participant to the group if not already present.
        Returns True if the participant was added, False otherwise.
        '''

        if user_id in self.participants:
            return False
        
        self.participants.add(user_id)
        return True
    
    def remove_participant(self, user_id: int) -> bool:
        '''
        Removes a participant from the group if present.
        Return True if participant was removed, False otherwise
        '''

        if user_id not in self.participants:
            return False
    
        self.participants.remove(user_id)
        return True
    
    def add_expense(self, expense: Expense):
        '''
        Adds an expense to the group expenses list.
        Updates the balance sheet with the new expense.
        '''

        if expense.id not in self.expenses:
            self.expenses.add(expense.id)
        
    def remove_expense(self, expense_id: int) -> bool:
        '''
        Removes an expense from the group expenses if present.
        Return True if expense was removed, False otherwise
        '''

        if expense_id not in self.expenses:
            return False
        
        self.expenses.remove(expense_id)
        return True
    
    def add_settlement(self, settlement_id: int):
        '''
        Adds a settlement to the group settlements list.
        Return True if settlement was added, False otherwise
        '''

        if settlement_id not in self.settlements:
            self.settlements.add(settlement_id) 

    def remove_settlement(self, settlement_id: int) -> bool:
        '''
        Removes a settlement from the group settlements if present.
        Return True if settlement was removed, False otherwise
        '''

        if settlement_id not in self.settlements:
            return False
        
        self.settlements.remove(settlement_id)
        return True