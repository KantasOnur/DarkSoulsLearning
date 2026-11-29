import math

from Player import Player
from state import State

DODGE_ANIMATIONS = {680, 700, 701, 702, 703}
HURT_ANIMATIONS = {2016, 2017, 2040}

# Reward for emptying the boss's health bar, penalty for emptying the player's,
# and terminal bonuses. Damage is scaled by the largest health seen so far.
BOSS_DAMAGE_REWARD = 20.0  # doubled from 10: an R1 (38 HP) is now ~0.9, so trading
                           # hits with the boss pays instead of backing off
# Damage taken costs PLAYER_DAMAGE_PENALTY x the fraction of the player's HP lost,
# so bigger hits cost more. At 5 the average boss hit (178 of 659 HP over 102
# fights) cost 1.35, less than one connecting attack earns (1.78): trading hits
# paid, and the agent swung into attacks like 3006. At 13 an average hit costs
# ~3.5, two connecting attacks, and a 264-HP hit ~5.2.
PLAYER_DAMAGE_PENALTY = 13.0
VICTORY_REWARD = 10.0
DEATH_PENALTY = 5.0
FRAME_PENALTY = 0.0  # off while every fight ends in death: a time cost then only rewards
                     # dying sooner. Bring back (~0.0003) once the agent starts winning.

# Stalling: once the boss has gone STALL_GRACE_FRAMES without losing HP, every
# further STALL_TICK_FRAMES cost STALL_PENALTY (at 3.5 s, 4 s, ...: 0.2/s).
# Replaces a distance penalty, which punished position rather than results and
# swamped the objective. The clock starts with the fight and restarts on any hit.
STALL_GRACE_FRAMES = 180
STALL_TICK_FRAMES = 30
STALL_PENALTY = 0.1

# Shaping for wasted actions, judged frame by frame by ActionTracker. These are
# tie-breakers and must stay small next to the objective above (when they
# swamped it, return and boss damage correlated only 0.26).
HIT_BONUS = 0.25                # per attack that connects, on top of the damage
# A missed swing costs 1.5 connecting swings. A connecting R1 (two-handed
# Broadsword: 62 of the boss's 813 HP; 38 one-handed) plus HIT_BONUS is ~1.78,
# so a miss is ~2.66 and a swing pays when more than 60% connect (the agent hit
# 72% over its last 43 fights at 1x). R1_DAMAGE must match the grip: the
# avoided-attack prize is scaled from it too.
R1_DAMAGE, BOSS_MAX_HEALTH = 62, 813
CONNECTING_ATTACK = BOSS_DAMAGE_REWARD * R1_DAMAGE / BOSS_MAX_HEALTH + HIT_BONUS
MISSED_ATTACK_PENALTY = 1.5 * CONNECTING_ATTACK  # the swing reached its recovery without hurting the boss
# Rolls themselves are free, failed or not (FAILED_DODGE_PENALTY below).
NEEDLESS_DODGE_PENALTY = 0.0    # rolled while the boss was not attacking
ROLL_COST = 0.0                 # every roll
# Stamina dropping below 0 (no roll or attack until it recovers) costs half a
# connecting attack (~0.89). At 0.15 it ran dry 8.4 times a fight.
EXHAUSTION_PENALTY = 0.5 * CONNECTING_ATTACK
DODGE_REWARD = 0.0              # rolls themselves earn nothing; avoiding the attack does:
# A boss attack the player sits through unhurt (no HP lost from its first frame
# to its last) earns 1.2 connecting attacks, however it was avoided: a roll, a
# step back or circling behind. Only attacks that started or came within
# AVOID_RANGE count, so standing across the arena while the boss swings at
# nothing earns nothing.
AVOIDED_ATTACK_REWARD = 1.2 * CONNECTING_ATTACK  # ~2.13
# ...but only while fighting: the prize is paid if the player hit the boss in the
# AVOID_HIT_BEFORE_FRAMES before the attack ended, or lands a hit within
# AVOID_HIT_AFTER_FRAMES after it (dodge, then punish). Avoiding attacks without
# attacking earned more than attacking, so the agent stopped swinging.
# Extra prize, in avoided-attack prizes, for getting through an attack the agent
# keeps falling for. Paid whenever it is avoided in range, fighting or not. Over
# 97 fights 3006 hit 67 times and was avoided twice (20% of all hits taken; 33
# of them mid-swing). Next worst: 3010 (95% hit), 3007 (89%), 3012, 3000, 3001 (~75%).
HARD_ATTACK_BONUS = {}  # was {3006: 2.0}; replaced by the larger damage penalty
AVOID_HIT_BEFORE_FRAMES = 300   # 5 s
AVOID_HIT_AFTER_FRAMES = 180    # 3 s
# A roll that gets hit during it or within FAILED_DODGE_GRACE_FRAMES after it is
# still judged and counted, but costs nothing extra: the damage penalty, which
# scales with the hit, already pays for it (it was 1.5 avoided attacks, ~3.2).
FAILED_DODGE_PENALTY = 0.0
AVOID_RANGE = 6.0               # metres, horizontal, centre to centre (fights start at ~5.4)
FAILED_DODGE_GRACE_FRAMES = 30  # a hit this soon after a roll ends still counts against it
ATTACK_HIT_GRACE_FRAMES = 15    # boss damage this soon after an attack ends is still its hit
                                # (a plunging attack registered 10 frames after landing)
# -1 walking or standing; 3020/3021 the fight intro (waiting below the ledge while the
# player is up there). Anything else is an attack.
BOSS_IDLE_ANIMATIONS = {-1, None, 3020, 3021}


def is_boss_attack(animation) -> bool:
    """The boss's attacks are 30xx (seen: 3000-3014, 3022, 3023); 1500, 701 and the
    death (2255) are not, so sitting through them earns nothing."""
    return animation is not None and 3000 <= animation < 3100 and animation not in BOSS_IDLE_ANIMATIONS


class _Action:
    def __init__(self, kind, animation):
        self.kind = kind          # "attack" or "dodge"
        self.animation = animation
        self.hit_boss = False
        self.boss_attacked = False
        self.judged = False       # the attack/needless verdict has been given
        self.missed = False
        self.failed = False
        self.settled = False      # a roll's final verdict (dodged / failed / needless) is out
        self.damage = 0           # boss HP this attack took
        self.boss_animations = set()  # boss attack animations seen during the action
        self.boss_before = None       # boss animation on the roll's first frame
        self.boss_after = None        # boss animation on the frame the roll ended
        self.boss_idle = False        # boss idle before, during or right after the roll
        self.boss_attacks = set()     # boss attacks (numbered as they start) seen during it
        self.start_frame = 0


class ActionTracker:
    """Follow the player's attacks and rolls frame by frame and score them.

    Attack and roll frames are not decision frames, so the Rewarder alone (which
    compares decision frames) cannot tell what happened inside them. track() is
    called on every gameplay frame of an episode; penalties are queued and paid
    into the next calculate_reward(). Verdicts are given at the action's ready
    frame (the first frame the agent can act again), so they land on the
    decision that started the action:
      - attack: missed if the boss lost no HP; refunded if a late hit lands
        before the swing ends.
      - roll: needless if the boss is idle just before, at any frame during,
        or right after it; failed if the player loses HP during the roll or
        just after it; otherwise dodged, given once the grace window has
        passed. Rolls are only counted: no penalty, no prize.
      - boss attack: avoided (AVOIDED_ATTACK_REWARD) if it ends without the
        player losing HP, the player was within AVOID_RANGE during it, and the
        player hit the boss within 5 s before it ended or 3 s after. Attacks
        in HARD_ATTACK_BONUS also pay their bonus whenever avoided in range.
      - stalling: STALL_PENALTY every 0.5 s once the boss has gone 3 s
        without losing HP.
      - stamina: exhausted (a penalty) each time it drops below 0.
    `messages` holds a readable line for each verdict given on the current frame.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self.action = None
        self.last_dodge = None        # the most recent finished roll
        self.since_dodge = 0          # frames since it finished
        self.last_attack = None       # the most recent finished attack
        self.since_attack = 0
        self.prev_player_health = None
        self.prev_boss_health = None
        self.shaping = 0.0
        self.events = []              # what happened this frame, for traces
        self.messages = []            # the same, readable, for the console
        self.frame = 0                # frames since reset
        self.prev_boss_animation = None
        self.boss_attack = 0          # number of the boss's current attack
        self.dodged_attacks = set()   # boss attacks a dodge has already been paid for
        self.prev_stamina = None
        self.counts = {"missed_attacks": 0, "failed_dodges": 0, "needless_dodges": 0, "dodges": 0,
                       "rolls": 0, "exhaustions": 0,
                       "stalls": 0, "hits": 0, "avoided": 0,
                       "hard_avoided": 0}
        self.boss_swing = None          # the boss attack in progress: [animation, hurt, in range]
        self.pending_avoided = []       # avoided attacks waiting for a hit: (animation, deadline frame)
        # Per boss attack animation: how often it was avoided, and what the player
        # was doing when it hit ("attacking", "rolling" or "other").
        self.attack_stats = {}
        self.prev_player_kind = "other"
        self.hit_kind = "other"
        self.since_boss_damage = 0     # frames since the boss last lost HP (or the fight began)
        self.since_hit = 10 ** 9        # frames since the boss last lost HP (none yet: never)

    def _penalize(self, key, amount):
        self.shaping -= amount
        self.counts[key] += 1
        self.events.append(key[:-1])

    def _say(self, action, text):
        self.messages.append(f"{text:15s} anim {action.animation}"
                             f"{'' if action.kind == 'attack' else ' boss ' + _boss_anims(action)}")

    def _fail_dodge(self, action, damage):
        if action is not None and action.kind == "dodge" and not action.failed:
            action.failed = action.settled = True
            self._penalize("failed_dodges", FAILED_DODGE_PENALTY)
            self._say(action, f"FAILED DODGE -{damage} HP")

    def _settle_dodge(self, action):
        """Give a finished roll that was neither failed nor needless its 'dodged' verdict."""
        if action is None or action.settled:
            return
        action.settled = True
        if action.boss_idle or action.failed:
            return
        change = f"{action.boss_before} -> {action.boss_after}"
        self.counts["dodges"] += 1
        self.events.append("dodged")
        new = action.boss_attacks - self.dodged_attacks
        if new and DODGE_REWARD:
            self.dodged_attacks |= new
            self.shaping += DODGE_REWARD
            self.messages.append(f"{'DODGED':15s} anim {action.animation} boss {change} +{DODGE_REWARD}")
        else:
            self.messages.append(f"{'DODGED':15s} anim {action.animation} boss {change}")

    def _stats(self, animation):
        return self.attack_stats.setdefault(animation, {"avoided": 0, "attacking": 0,
                                                        "rolling": 0, "other": 0})

    def _pay_avoided(self, attack, note=""):
        self.shaping += AVOIDED_ATTACK_REWARD
        self.counts["avoided"] += 1
        self.events.append("avoided")
        self.messages.append(f"{'AVOIDED ATTACK':15s} boss {attack} +{AVOIDED_ATTACK_REWARD:.2f}{note}")

    def _follow_boss_attack(self, animation, previous, player_damage, distance, boss_hurt):
        """Pay AVOIDED_ATTACK_REWARD for each boss attack that ends without hurting the
        player, if the player is fighting too (a hit shortly before or after it)."""
        if boss_hurt:
            for attack, _ in self.pending_avoided:
                self._pay_avoided(attack, " (hit after it)")
            self.pending_avoided = []
        for attack, deadline in [p for p in self.pending_avoided if p[1] < self.frame]:
            self.messages.append(f"{'AVOIDED ATTACK':15s} boss {attack} no prize: no hit within "
                                 f"{AVOID_HIT_BEFORE_FRAMES // 60}s before or {AVOID_HIT_AFTER_FRAMES // 60}s after")
        self.pending_avoided = [p for p in self.pending_avoided if p[1] >= self.frame]
        swing = self.boss_swing
        if swing is not None and player_damage > 0:
            if not swing[1]:  # the hit replaced the player's animation: use the last frame's
                self._stats(swing[0])[self.prev_player_kind] += 1
                self.hit_kind = self.prev_player_kind
            swing[1] = True  # damage on this frame belongs to the attack running on the last one
        if swing is not None and animation != previous:
            attack, hurt, in_range = swing
            if hurt:
                self.messages.append(f"{'HIT BY ATTACK':15s} boss {attack} "
                                     f"(player was {self.hit_kind})")
            elif in_range:
                self._stats(attack)["avoided"] += 1
                bonus = HARD_ATTACK_BONUS.get(attack, 0.0) * AVOIDED_ATTACK_REWARD
                if bonus:
                    self.shaping += bonus
                    self.counts["hard_avoided"] += 1
                    self.events.append("hard_avoided")
                    self.messages.append(f"{'AVOIDED HARD':15s} boss {attack} bonus +{bonus:.2f}")
                if self.since_hit < AVOID_HIT_BEFORE_FRAMES:
                    self._pay_avoided(attack)
                else:
                    self.pending_avoided.append((attack, self.frame + AVOID_HIT_AFTER_FRAMES))
            self.boss_swing = swing = None
        if swing is None and animation != previous and is_boss_attack(animation):
            self.boss_swing = swing = [animation, False, False]
        if swing is not None and distance is not None and distance <= AVOID_RANGE:
            swing[2] = True

    def _boss_hit(self, action, damage):
        first = not action.hit_boss
        action.hit_boss = True
        action.damage += damage
        if first:
            self.shaping += HIT_BONUS
            self.counts["hits"] += 1
        if action.missed:  # a late hit: take the miss back
            action.missed = False
            self.shaping += MISSED_ATTACK_PENALTY
            self.counts["missed_attacks"] -= 1
            self.events.append("late_hit_refund")
            self._say(action, f"LATE HIT -{damage} (miss cancelled)")
        elif first:
            self.events.append("attack_hit")
            self._say(action, f"HIT boss -{damage}")
        else:
            self._say(action, f"HIT again -{damage}")

    def _judge(self, action):
        if action.judged:
            return
        action.judged = True
        if action.kind == "attack" and not action.hit_boss:
            action.missed = True
            self._penalize("missed_attacks", MISSED_ATTACK_PENALTY)
            self._say(action, "MISSED ATTACK")
        elif action.kind == "dodge" and action.boss_idle:
            action.settled = True
            self._penalize("needless_dodges", NEEDLESS_DODGE_PENALTY)
            self.messages.append(f"{'NEEDLESS DODGE':15s} anim {action.animation} boss "
                                 f"{action.boss_before} -> {_boss_anims(action)} -> {action.boss_after}")

    def track(self, state: State):
        player, boss = state.player, state.boss
        self.events = []
        self.messages = []
        self.frame += 1
        boss_damage = _drop(self.prev_boss_health, boss._health)
        player_damage = _drop(self.prev_player_health, player._health)
        boss_hurt, player_hurt = boss_damage > 0, player_damage > 0
        self.prev_boss_health, self.prev_player_health = boss._health, player._health
        boss_animation = boss._animation
        boss_attacking = boss_animation not in BOSS_IDLE_ANIMATIONS
        boss_previous, self.prev_boss_animation = self.prev_boss_animation, boss_animation
        if boss_attacking and boss_animation != boss_previous:
            self.boss_attack += 1
        self.since_hit = 0 if boss_hurt else self.since_hit + 1
        self._follow_boss_attack(boss_animation, boss_previous, player_damage,
                                 _distance(player._position, boss._position), boss_hurt)
        stamina = player._stamina
        if stamina is not None and stamina < 0 and (self.prev_stamina is None or self.prev_stamina >= 0):
            self._penalize("exhaustions", EXHAUSTION_PENALTY)
            self.messages.append(f"{'EXHAUSTED':15s} stamina {self.prev_stamina} -> {stamina}")
        self.prev_stamina = stamina
        self.since_boss_damage = 0 if boss_hurt else self.since_boss_damage + 1
        over = self.since_boss_damage - STALL_GRACE_FRAMES
        if over > 0 and over % STALL_TICK_FRAMES == 0 and boss._health:
            self._penalize("stalls", STALL_PENALTY)  # at 3.5 s, 4 s, 4.5 s, ...
            if over == STALL_TICK_FRAMES:
                self.messages.append(f"{'NO DAMAGE':15s} boss unhurt for "
                                     f"{self.since_boss_damage / 60:.1f}s, -{STALL_PENALTY} every 0.5s")

        # Damage on this frame belongs to the action running on the last frame
        # (a hit replaces the roll animation on the same frame).
        action = self.action
        if action is not None:
            if boss_hurt and action.kind == "attack":
                self._boss_hit(action, boss_damage)
            if player_hurt:
                self._fail_dodge(action, player_damage)
        if (boss_hurt and (action is None or action.kind != "attack")
                and self.last_attack is not None and self.since_attack <= ATTACK_HIT_GRACE_FRAMES):
            self._boss_hit(self.last_attack, boss_damage)
        if player_hurt and action is None and self.since_dodge <= FAILED_DODGE_GRACE_FRAMES:
            self._fail_dodge(self.last_dodge, player_damage)
        self.since_dodge += 1
        self.since_attack += 1
        if self.since_dodge > FAILED_DODGE_GRACE_FRAMES:
            self._settle_dodge(self.last_dodge)

        animation, frame = player._animation, player._anim_frame
        # The roll's id can linger after it ends, so only its frames before the
        # ready frame count as rolling.
        self.prev_player_kind = (
            "attacking" if Player.is_attack(animation) else
            "rolling" if frame < Player.DODGE_READY_FRAMES.get(animation, -1) else "other")
        if Player.is_attack(animation):
            kind, ready = "attack", Player.ATTACK_READY_FRAME
        elif animation in Player.DODGE_READY_FRAMES:
            kind, ready = "dodge", Player.DODGE_READY_FRAMES[animation]
        else:
            kind, ready = None, None

        # Recovery and plunge fall/landing animations carry on the same attack.
        if (action is not None and action.kind == "attack" and animation != action.animation
                and Player.continues_attack(animation)):
            action.animation = animation
        # A new action starts on a new animation id, or on the same id restarting.
        elif action is not None and (animation != action.animation or frame == 0):
            if action.kind == "dodge":
                action.boss_after = boss_animation
                action.boss_idle |= not boss_attacking
            self._judge(action)
            if action.kind == "dodge":
                self._settle_dodge(self.last_dodge)
                self.last_dodge, self.since_dodge = action, 0
            else:
                self.last_attack, self.since_attack = action, 0
            self.action = action = None
        if kind is not None and action is None:
            self.action = action = _Action(kind, animation)
            action.boss_before = boss_previous
            action.boss_idle = boss_previous in BOSS_IDLE_ANIMATIONS
            self.events.append(f"{kind}_start")
            if kind == "dodge":
                self._penalize("rolls", ROLL_COST)
        if action is None:
            return
        if boss_attacking:
            action.boss_attacked = True
            action.boss_animations.add(boss_animation)
            action.boss_attacks.add(self.boss_attack)
        else:
            action.boss_idle = True
        # Attacks are judged when the agent can act again; rolls when they end,
        # since the boss animation right after the roll decides "needless".
        if frame >= ready and action.kind == "attack":
            self._judge(action)

    def take_shaping(self) -> float:
        shaping, self.shaping = self.shaping, 0.0
        return shaping


def _boss_anims(action):
    return "/".join(str(a) for a in sorted(action.boss_animations)) or "idle"


def _distance(a, b):
    if a is None or b is None:
        return None
    return math.hypot(a[0] - b[0], a[2] - b[2])


def _drop(before, after):
    if before is None or after is None:
        return 0
    return max(0, before - after)


class Rewarder:
    """Reward one transition: from state.prev (the last valid state) to now."""

    def __init__(self):
        self.max_player_health = 1
        self.max_boss_health = 1
        self.actions = ActionTracker()

    def begin_episode(self):
        self.actions.reset()

    def track(self, state: State):
        """Call on every gameplay frame of an episode (not only decision frames)."""
        self.actions.track(state)

    def observe(self, state: State):
        if state.player._health is not None:
            self.max_player_health = max(self.max_player_health, state.player._health)
        if state.boss._health is not None:
            self.max_boss_health = max(self.max_boss_health, state.boss._health)

    def boss_damage(self, state: State) -> int:
        return _drop(state.prev.boss._health, state.boss._health)

    def player_damage(self, state: State) -> int:
        return _drop(state.prev.player._health, state.player._health)

    def is_boss_hurt(self, state: State) -> bool:
        return self.boss_damage(state) > 0

    def is_player_hurt(self, state: State) -> bool:
        return self.player_damage(state) > 0

    def is_player_dead(self, state: State) -> bool:
        return state.player._health == 0

    def is_boss_dead(self, state: State) -> bool:
        killed = (state.boss._health == 0 and state.prev is not None
                  and bool(state.prev.boss._health))
        return bool(state.boss._defeated) or killed

    def has_overused_stamina(self, state: State) -> bool:
        return (state.prev.player._stamina is not None and state.player._stamina is not None
                and state.prev.player._stamina > 0 >= state.player._stamina)

    def calculate_reward(self, state: State, frames: int = 1) -> float:
        self.observe(state)
        reward = BOSS_DAMAGE_REWARD * self.boss_damage(state) / self.max_boss_health
        reward -= PLAYER_DAMAGE_PENALTY * self.player_damage(state) / self.max_player_health
        reward -= FRAME_PENALTY * frames
        reward += self.actions.take_shaping()
        if self.is_boss_dead(state):
            reward += VICTORY_REWARD
        if self.is_player_dead(state):
            reward -= DEATH_PENALTY
        return reward
