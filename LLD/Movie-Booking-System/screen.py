from typing import List

from seat import Seat


class Screen:
    # Not modelled: preventing two shows from overlapping on a screen (admin/scheduling concern).

    def __init__(self, id: str, name: str) -> None:
        self.id = id
        self.name = name
        self.seats: List[Seat] = []

    def add_seat(self, seat: Seat) -> None:
        self.seats.append(seat)
