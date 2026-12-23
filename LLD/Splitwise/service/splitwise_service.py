from typing import List, Dict, Optional

from core.user import User
from core.group import Group
from core.split_strategy import SplitStrategy
from core.expense import Expense, ExpenseFactory
from core.settlement import Settlement
from core.balance_sheet import BalanceSheet, Txn

from repository.user import UserRepository
from repository.group import GroupRepository
from repository.expense import ExpenseRepository
from repository.settlement import SettlementRepository


class SplitwiseService:

    def __init__(self):
        self.userRepo = UserRepository()
        self.groupRepo = GroupRepository()
        self.expenseRepo = ExpenseRepository()
        self.settlementRepo = SettlementRepository()

    def create_user(self, id, name, email) -> Optional[User]:
        
        if self.userRepo.getUserById(id) is not None:
            print(f'User {id} Already Exists')
            return None
        
        user = User(id, name, email)
        self.userRepo.addUser(user)

        return user

    def create_group(self, id, name) -> Optional[Group]:
        
        if self.groupRepo.getGroupById(id) is not None:
            print(f'Group {id} Already Exists')
            return None
        
        group = Group(name, id)
        self.groupRepo.addGroup(group)

        return group

    def add_user_to_group(self, user_id, group_id) -> bool:
        
        group = self.groupRepo.getGroupById(group_id)
        user = self.userRepo.getUserById(user_id)

        if user is None or group is None:
            return False
        
        group.add_participant(user.id)
        balance_sheet = group.balance_sheet
        balance_sheet.add_user(user.id)

        return True


    def remove_user_from_group(self, user_id, group_id) -> bool:
        group = self.groupRepo.getGroupById(group_id)
        user = self.userRepo.getUserById(user_id)

        if user is None or group is None:
            return False
        
        balance_sheet = group.balance_sheet
        if not balance_sheet.can_remove_user(user_id):
            return False
        
        group.remove_participant(user.id)
        balance_sheet.remove_user(user.id)
        return True

    def add_expense(self, id, description, split_strategy: SplitStrategy, group_id, payer_id) -> Optional[Expense]:
        
        if self.expenseRepo.getExpenseById(id) is not None:
            print(f'Expense {id} Already Exists')
            return None
        
        group = self.groupRepo.getGroupById(group_id)
        if group is None:
            print(f'Group {group_id} does not exist')
            return None

        splits = split_strategy.getSplit()
        amount = split_strategy.getAmount()
        expense = ExpenseFactory().create(id, amount, description, payer_id, splits)

        if expense is None:
            return None

        self.expenseRepo.addExpense(expense)

        group.add_expense(expense)

        balance_sheet = group.balance_sheet
        transactions = []
        for payee_id, amount in splits.items():
            transactions.append(Txn(payer_id, payee_id, amount))

        balance_sheet.update_balance(transactions)

        return expense

    
    def remove_expense(self, expense_id, group_id) -> bool:
        
        expense = self.expenseRepo.getExpenseById(expense_id)
        if expense is None:
            print(f'Expense {id} does not exist')
            return False
        
        group = self.groupRepo.getGroupById(group_id)
        if group is None:
            print(f'Group {group_id} does not exist')
            return False

        group.remove_expense(expense.id)

        balance_sheet = group.balance_sheet
        transactions = []
        for payee_id, amount in expense.payee_map.items():
            transactions.append(Txn(payee_id, expense.payer_id, amount))

        balance_sheet.update_balance(transactions)

        return True

    def add_settlement(self, id, amount, description, payer_id, receiver_id, group_id) -> Optional[Settlement]:

        group = self.groupRepo.getGroupById(group_id)
        if group is None:
            print(f'Group {group_id} does not exist')
            return None
        
        settlement = Settlement(id, amount, description, payer_id, receiver_id)
        self.settlementRepo.addSettlement(settlement)

        group.add_settlement(settlement.id)

        balance_sheet = group.balance_sheet
        transaction = Txn(payer_id, receiver_id, amount)
        balance_sheet.update_balance([transaction])

        return settlement


    def remove_settlement(self, settlement_id, group_id) -> bool:
        
        settlement = self.settlementRepo.getSettlementById(settlement_id)
        if settlement is None:
            print(f'Settlement {settlement_id} does not exist')
            return False
        
        group = self.groupRepo.getGroupById(group_id)
        if group is None:
            print(f'Group {group_id} does not exist')
            return False
        
        group.remove_settlement(settlement_id)

        balance_sheet = group.balance_sheet
        transaction = Txn(settlement.receiver_id, settlement.payer_id, settlement.amount)

        balance_sheet.update_balance([transaction])

        return True

    
    def get_balances(self, user_id, group_id) -> Optional[Dict[int, float]]:
        
        group = self.groupRepo.getGroupById(group_id)
        user = self.userRepo.getUserById(user_id)

        if user is None or group is None:
            return None

        balance_sheet = group.balance_sheet
        balances = balance_sheet.get_balance(user.id)

        return balances


