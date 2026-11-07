from abc import ABC, abstractmethod
from state import State

class Event(ABC):
    @abstractmethod
    def __init__(self, state: State):
        pass
    @abstractmethod
    def handle(self):
        pass


class TeleportArena(Event):

    def __init__(self, state: State):
        super()
        self.arenaLocation = state.boss.arena
        self.player = state.player

    def handle(self):
        self.player.setPosition(self.arenaLocation)
