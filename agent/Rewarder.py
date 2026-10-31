from state import State

DODGE_ANIMATIONS = {680, 700, 701, 702, 703}
HURT_ANIMATIONS = {2016, 2017, 2040}

class Rewarder:

    def is_boss_hurt(self, state: State) -> bool:
        return state.boss._health < state.prev.boss._health

    def is_player_hurt(self, state: State) -> bool:
        return state.player._health < state.prev.player._health

    def has_overused_stamina(self, state: State) -> bool:
        return state.prev.player._stamina >= 0 and state.player.stamina < 0 
    
    def __init__(self):
        pass

    def calculate_reward(self, state: State) -> int:
        reward = 0
        
        if self.is_boss_hurt(state): reward = 50
        elif self.is_player_hurt(state): reward = -200
        
        return reward
