from domain.employee import Employee
from typing import Optional

# Storage for Employee Repository

class EmployeeRepository:

    def __init__(self):
        self.employees = []

    def addEmployee(self, employee: Employee):
        self.employees.append(employee)
        return employee

    def getEmployee(self, employeeId) -> Optional[Employee]:
        
        for employee in self.employees:
            if employee.id == employeeId:
                return employee
        
        return None

        


