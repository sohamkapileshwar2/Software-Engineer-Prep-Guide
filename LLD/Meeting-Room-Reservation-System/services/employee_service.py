from repositories.employee_repository import EmployeeRepository

from domain.employee import Employee

# Service Layer for Employee

class EmployeeService:

    def __init__(self, employeeRepository: EmployeeRepository):
        self.employeeRepository = employeeRepository

    def createEmployee(self, employee: Employee):
        return self.employeeRepository.addEmployee(employee)

    def getEmployeeById(self, employeeId):
        return self.employeeRepository.getEmployee(employeeId)

