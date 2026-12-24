from abc import ABC, abstractmethod
from dataclasses import dataclass

from typing import List, Tuple

from driver import Driver

@dataclass
class GetDriverAttributes:

    drivers : List[Driver]
    source : Tuple[int, int]
    destination : Tuple[int, int]

class DriverSelector(ABC):

    @abstractmethod
    def get_driver(self, attributes : GetDriverAttributes):
        pass

class ProximityBasedSelector(DriverSelector):

    MAX_DISTANCE = 10

    def get_driver(self, attributes : GetDriverAttributes):

        selected = None
        selected_distance = float('inf')

        for driver in attributes.drivers:
            lat, long = driver.get_location()
            dist = abs(lat - attributes.source[0]) + abs(long - attributes.source[1])
            if dist < selected_distance and dist < self.MAX_DISTANCE:
                selected = driver
                selected_distance = dist

        return selected
