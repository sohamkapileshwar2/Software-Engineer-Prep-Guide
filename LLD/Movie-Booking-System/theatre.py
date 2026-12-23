from typing import List

from screen import Screen


class Theatre:
    # City / location search is intentionally out of scope (would live in a catalog service).

    def __init__(self, id: str, name: str, address: str) -> None:
        self.id = id
        self.name = name
        self.address = address
        self.screens: List[Screen] = []

    def add_screen(self, screen: Screen) -> None:
        self.screens.append(screen)
