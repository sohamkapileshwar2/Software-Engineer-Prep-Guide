import time
from abc import ABC, abstractmethod
from decimal import Decimal
from typing import List


class PaymentStrategy(ABC):

    @abstractmethod
    def pay(self, amount: Decimal) -> bool:
        """Returns success / failure."""

    @abstractmethod
    def refund(self, amount: Decimal) -> None:
        pass


class _SimulatedPayment(PaymentStrategy):
    """Fake gateway. `succeed` forces the outcome, `delay` simulates a slow gateway (for tests).
    Real gateway: also needs an idempotency key and a transaction id for refunds."""

    def __init__(self, succeed: bool = True, delay: float = 0) -> None:
        self.succeed = succeed
        self.delay = delay
        self.charges: List[Decimal] = []
        self.refunds: List[Decimal] = []

    def pay(self, amount: Decimal) -> bool:
        time.sleep(self.delay)
        if self.succeed:
            self.charges.append(amount)
        return self.succeed

    def refund(self, amount: Decimal) -> None:
        self.refunds.append(amount)


class UPIPayment(_SimulatedPayment):
    pass


class CardPayment(_SimulatedPayment):
    pass
