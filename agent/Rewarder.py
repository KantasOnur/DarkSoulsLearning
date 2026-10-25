from state import State

DODGE_ANIMATIONS = {680, 700, 701, 702, 703}


def is_boss_damaged(state: State) -> bool:
    return (state.prev is not None and state.boss._health is not None
            and state.prev.boss._health is not None
            and state.boss._health < state.prev.boss._health)


class Rewarder:
    def __init__(self):
        self._start = None
        self._previous = None
        self._new_dodge = False
        self._overlap = False
        self._damage_free = True
        self._scored = False

    def is_attack_dodged(self, state: State) -> bool:
        """Use observations collected throughout the valid-to-valid transition."""
        return bool(state.is_valid and self._new_dodge and self._overlap
                    and self._damage_free)

    def calculate_reward(self, state: State) -> int:
        """Call after EVERY refresh; reward is emitted only on valid states."""
        if state.prev is None:
            self.__init__()
            return 0

        if state.prev is not self._start:
            self._start = state.prev
            self._previous = (state.prev.player._health, state.prev.player._animation,
                              state.prev.player._anim_frame)
            self._new_dodge = False
            self._overlap = False
            self._damage_free = True
            self._scored = False
        if self._scored:
            return 0

        health = state.player._health
        animation = state.player._animation
        frame = state.player._anim_frame
        previous_health, previous_animation, previous_frame = self._previous

        # Detect entry into a dodge or a same-ID restart using the player's
        # existing frame counter. A roll already completed at the starting
        # valid state must not earn another reward on every following frame.
        if animation in DODGE_ANIMATIONS and (
                animation != previous_animation or frame < previous_frame):
            self._new_dodge = True
        if (self._new_dodge and animation in DODGE_ANIMATIONS
                and state.boss._animation not in (None, -1)):
            self._overlap = True

        # Compare every adjacent frame so healing cannot conceal earlier damage.
        if (health is None or previous_health is None or animation is None
                or previous_animation is None or state.boss._animation is None):
            self._damage_free = False
        elif health <= 0 or health < previous_health:
            self._damage_free = False
        self._previous = (health, animation, frame)

        if not state.is_valid:
            return 0
        self._scored = True
        reward = 100 if is_boss_damaged(state) else 0
        if self.is_attack_dodged(state):
            reward += 50
        return reward
