import math

from Player import Player
from state import State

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
# further STALL_TICK_FRAMES cost STALL_PENALTY (at 7.5 s, 8 s, ...: 0.2/s).
# Replaces a distance penalty, which punished position rather than results and
# swamped the objective. The clock starts with the fight and restarts on any hit,
# and when a boss attack is avoided in range (the player is fighting, not stalling).
STALL_GRACE_FRAMES = 420  # 7 s (was 3 s)
STALL_TICK_FRAMES = 30
STALL_PENALTY = 0.1

# Shaping for wasted actions, judged frame by frame by ActionTracker. All off
# (2026-12-08): the reward is the objective above plus the stall penalty. The
# shaping terms kept pulling against each other (avoid prizes made the agent
# stop swinging, miss penalties made it timid, ...) and every retune set the
# critic back; over fights 902-955 it won 22% against 30% before. The verdicts
# are still judged, counted and logged, so a term can come back if one habit
# clearly needs it.
SHAPING = False
HIT_BONUS = 0.25 * SHAPING      # per attack that connects, on top of the damage
# A connecting R1 (two-handed Broadsword: 62 of the boss's 813 HP; 38 one-handed) is ~1.53.
# R1_DAMAGE must match the grip: the other prizes and penalties scale from it.
R1_DAMAGE, BOSS_MAX_HEALTH = 62, 813
CONNECTING_ATTACK = BOSS_DAMAGE_REWARD * R1_DAMAGE / BOSS_MAX_HEALTH + HIT_BONUS
# Off (2026-12-09): with it a swing paid only above 50% accuracy, and the agent
# learned to swing only when sure (4.4 swings a minute, 67% landing, no wins over
# 337 fights). A miss still costs stamina, recovery frames and the chance of being
# hit mid-swing; STALL_PENALTY is what costs not attacking.
MISSED_ATTACK_PENALTY = 0.0  # was CONNECTING_ATTACK (~1.53)
# Stamina dropping below 0 (no roll or attack until it recovers) costs half a
# connecting attack (~0.89). At 0.15 it ran dry 8.4 times a fight.
EXHAUSTION_PENALTY = 0.5 * CONNECTING_ATTACK * SHAPING
# A boss attack the player sits through unhurt (no HP lost from its first frame
# to its last) earns half a connecting attack, however it was avoided: a roll, a
# step back or circling behind. Only attacks that started or came within
# AVOID_RANGE count, so standing across the arena while the boss swings at
# nothing earns nothing.
# On regardless of SHAPING (2026-12-09): with every fight ending in death the
# damage penalty totals the same each fight, so it never taught the agent to stop
# trading hits (72 of 108 hits taken were mid-swing); this pays for not being hit
# now. At 1.2 (~2.13, more than a hit earns) the agent stopped attacking.
# Off for one run (2026-12-09), back on: without it (and with the miss penalty)
# the agent cut its swings from ~12 to ~4 a minute and stopped winning. It is paid
# only while fighting (a hit shortly before or after), so it also pays for swinging.
AVOIDED_ATTACK_REWARD = 0.5 * CONNECTING_ATTACK  # ~0.76
# Avoiding attacks, whether dodged or never thrown: every second the player is
# fighting (the boss lost HP within the last FIGHTING_FRAMES) and has lost no HP
# for UNHURT_GRACE_FRAMES pays UNHURT_REWARD_PER_SECOND. Nothing in it looks at
# position: it pays for not being hit, however the agent manages it. Every lost
# fight costs about the same total damage penalty, so avoiding a hit used to only
# delay it; this way a hit costs the stream it interrupts and a death the stream
# it ends. 0.2/s is the stall penalty's rate (the two never apply at once: the
# stall clock needs 7 s without a hit, this 5 s with one). A connecting R1 (~1.53)
# is worth 7.6 s of it, so landing hits still pays far more than lingering. It
# pays for long fights: lower it once the agent wins often.
UNHURT_REWARD_PER_SECOND = 0.2
FIGHTING_FRAMES = 300          # 5 s: the player hit the boss this recently
UNHURT_GRACE_FRAMES = 120      # 2 s: a hit stops the stream this long
# The avoided-attack prize is paid for avoiding a boss attack and landing a hit:
# the player hits the boss after the attack starts (in its recovery, say) or
# within AVOID_HIT_AFTER_FRAMES after it ends. A hit from before the attack
# started does not count (it did until 2026-12-09: 5 s before). Avoiding attacks
# without attacking earned more than attacking, so the agent stopped swinging.
# Hit by a boss attack in the middle of the player's own swing: a trade. Costs
# one connecting attack on top of the damage, so swinging into a boss attack
# earns at best 0 (the hit's +1.53 back) against +0.76 for avoiding it. Even
# with the avoid prize the agent was hit mid-swing 77 times in 30 fights (3005
# and 3006: 35 hits to 3 avoids): the damage alone never deterred it, since
# every fight that ends in death costs the same total damage penalty.
TRADED_HIT_PENALTY = CONNECTING_ATTACK  # ~1.53
AVOID_HIT_AFTER_FRAMES = 180    # 3 s
AVOID_RANGE = 6.0               # metres, horizontal, centre to centre (fights start at ~5.4)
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
    """One of the player's attacks, from its first frame until the next animation."""

    def __init__(self, animation):
        self.animation = animation
        self.hit_boss = False
        self.judged = False       # the hit/missed verdict has been given
        self.missed = False
        self.damage = 0           # boss HP this attack took


class ActionTracker:
    """Follow the player's attacks and the boss's attacks frame by frame and score them.

    Attack frames are not decision frames, so the Rewarder alone (which
    compares decision frames) cannot tell what happened inside them. track() is
    called on every gameplay frame of an episode; rewards and penalties are
    queued and paid into the next calculate_reward():
      - attack: missed if the boss lost no HP by its ready frame (the first
        frame the agent can act again); taken back if a late hit lands.
      - boss attack: avoided (AVOIDED_ATTACK_REWARD) if it ends without the
        player losing HP, the player was within AVOID_RANGE during it, and the
        player hits the boss after it starts or within 3 s after it ends. A hit
        taken mid-swing is a traded hit (TRADED_HIT_PENALTY).
      - unhurt: UNHURT_REWARD_PER_SECOND while the player has hit the boss in
        the last 5 s and lost no HP in the last 2 s.
      - stalling: STALL_PENALTY every 0.5 s once the boss has gone 7 s
        without losing HP; an attack avoided in range restarts the clock.
      - stamina: exhausted (a penalty) each time it drops below 0.
    Rolls are not tracked: they earn nothing and cost nothing.
    `messages` holds a readable line for each verdict given on the current frame.
    """

    def __init__(self):
        self.reset()

    def reset(self):
        self.action = None            # the player's attack in progress
        self.last_attack = None       # the most recent finished attack
        self.since_attack = 0
        self.prev_player_health = None
        self.prev_boss_health = None
        self.shaping = 0.0
        self.terms = {}               # shaping since the last reward, by term
        self.events = []              # what happened this frame, for traces
        self.messages = []            # the same, readable, for the console
        self.frame = 0                # frames since reset
        self.prev_boss_animation = None
        self.prev_stamina = None
        self.counts = {"missed_attacks": 0, "exhaustions": 0,
                       "stalls": 0, "hits": 0, "avoided": 0, "traded_hits": 0}
        self.boss_swing = None          # the boss attack in progress: [animation, hurt, in range, start frame]
        self.pending_avoided = []       # avoided attacks waiting for a hit: (animation, deadline frame)
        # Per boss attack animation: how often it was avoided, and what the player
        # was doing when it hit ("attacking", "rolling" or "other").
        self.attack_stats = {}
        self.prev_player_kind = "other"
        self.hit_kind = "other"
        self.boss_lost = 0             # HP lost since the last reward, added up frame by frame
        self.player_lost = 0
        self.since_boss_damage = 0     # frames since the boss last lost HP (or the fight began)
        self.since_hit = 10 ** 9        # frames since the boss last lost HP (none yet: never)
        self.since_hurt = 10 ** 9       # frames since the player last lost HP

    def _add(self, term, amount):
        self.shaping += amount
        if amount:
            self.terms[term] = self.terms.get(term, 0.0) + amount

    def _penalize(self, key, amount):
        self._add(key, -amount)
        self.counts[key] += 1
        self.events.append(key[:-1])

    def _say(self, action, text):
        self.messages.append(f"{text:15s} anim {action.animation}")

    def _stats(self, animation):
        return self.attack_stats.setdefault(animation, {"avoided": 0, "attacking": 0,
                                                        "rolling": 0, "other": 0})

    def _pay_avoided(self, attack, note=""):
        self._add("avoided", AVOIDED_ATTACK_REWARD)
        self.counts["avoided"] += 1
        self.events.append("avoided")
        prize = f" +{AVOIDED_ATTACK_REWARD:.2f}" if AVOIDED_ATTACK_REWARD else ""
        self.messages.append(f"{'AVOIDED ATTACK':15s} boss {attack}{prize}{note}")

    def _follow_boss_attack(self, animation, previous, player_damage, distance, boss_hurt):
        """Pay AVOIDED_ATTACK_REWARD for each boss attack that ends without hurting the
        player, if the player is fighting too (a hit shortly before or after it)."""
        if boss_hurt:
            for attack, _ in self.pending_avoided:
                self._pay_avoided(attack, " (hit after it)")
            self.pending_avoided = []
        for attack, deadline in [p for p in self.pending_avoided if p[1] < self.frame]:
            self.messages.append(f"{'AVOIDED ATTACK':15s} boss {attack} no prize: no hit during it "
                                 f"or within {AVOID_HIT_AFTER_FRAMES // 60}s after")
        self.pending_avoided = [p for p in self.pending_avoided if p[1] >= self.frame]
        swing = self.boss_swing
        if swing is not None and player_damage > 0:
            if not swing[1]:  # the hit replaced the player's animation: use the last frame's
                self._stats(swing[0])[self.prev_player_kind] += 1
                self.hit_kind = self.prev_player_kind
                if self.hit_kind == "attacking":
                    self._penalize("traded_hits", TRADED_HIT_PENALTY)
                    self.messages.append(f"{'TRADED HIT':15s} boss {swing[0]} hit the player mid-swing "
                                         f"-{TRADED_HIT_PENALTY:.2f}")
            swing[1] = True  # damage on this frame belongs to the attack running on the last one
        if swing is not None and animation != previous:
            attack, hurt, in_range, start = swing
            if hurt:
                self.messages.append(f"{'HIT BY ATTACK':15s} boss {attack} "
                                     f"(player was {self.hit_kind})")
            elif in_range:
                self.since_boss_damage = 0  # fighting, not stalling: restart the stall clock
                self._stats(attack)["avoided"] += 1
                if self.frame - self.since_hit >= start or not AVOIDED_ATTACK_REWARD:  # hit during it
                    self._pay_avoided(attack)
                else:
                    self.pending_avoided.append((attack, self.frame + AVOID_HIT_AFTER_FRAMES))
            self.boss_swing = swing = None
        if swing is None and animation != previous and is_boss_attack(animation):
            self.boss_swing = swing = [animation, False, False, self.frame]
        if swing is not None and distance is not None and distance <= AVOID_RANGE:
            swing[2] = True

    def _boss_hit(self, action, damage):
        first = not action.hit_boss
        action.hit_boss = True
        action.damage += damage
        if first:
            self._add("hit_bonus", HIT_BONUS)
            self.counts["hits"] += 1
        if action.missed:  # a late hit: take the miss back
            action.missed = False
            self._add("missed_attacks", MISSED_ATTACK_PENALTY)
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
        if not action.hit_boss:
            action.missed = True
            self._penalize("missed_attacks", MISSED_ATTACK_PENALTY)
            self._say(action, "MISSED ATTACK")

    def track(self, state: State):
        player, boss = state.player, state.boss
        self.events = []
        self.messages = []
        self.frame += 1
        boss_damage = _drop(self.prev_boss_health, boss._health)
        player_damage = _drop(self.prev_player_health, player._health)
        boss_hurt, player_hurt = boss_damage > 0, player_damage > 0
        self.prev_boss_health, self.prev_player_health = boss._health, player._health
        self.boss_lost += boss_damage
        self.player_lost += player_damage
        boss_animation = boss._animation
        boss_previous, self.prev_boss_animation = self.prev_boss_animation, boss_animation
        self.since_hit = 0 if boss_hurt else self.since_hit + 1
        self.since_hurt = 0 if player_hurt else self.since_hurt + 1
        if (self.since_hit < FIGHTING_FRAMES and self.since_hurt >= UNHURT_GRACE_FRAMES
                and player._health and boss._health):
            self._add("unhurt", UNHURT_REWARD_PER_SECOND / 60)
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
            self._penalize("stalls", STALL_PENALTY)  # at 7.5 s, 8 s, 8.5 s, ...
            if over == STALL_TICK_FRAMES:
                self.messages.append(f"{'NO DAMAGE':15s} boss unhurt for "
                                     f"{self.since_boss_damage / 60:.1f}s, -{STALL_PENALTY} every 0.5s")

        # Boss damage on this frame belongs to the attack running on the last frame,
        # or to the last attack if it ended within ATTACK_HIT_GRACE_FRAMES.
        action = self.action
        if boss_hurt and action is not None:
            self._boss_hit(action, boss_damage)
        elif (boss_hurt and self.last_attack is not None
                and self.since_attack <= ATTACK_HIT_GRACE_FRAMES):
            self._boss_hit(self.last_attack, boss_damage)
        self.since_attack += 1

        animation, frame = player._animation, player._anim_frame
        # What the player is doing, for telling traded hits apart. The roll's id can
        # linger after it ends, so only its frames before the ready frame count as rolling.
        self.prev_player_kind = (
            "attacking" if Player.is_attack(animation) else
            "rolling" if frame < Player.DODGE_READY_FRAMES.get(animation, -1) else "other")

        # Recovery and plunge fall/landing animations carry on the same attack.
        if (action is not None and animation != action.animation
                and Player.continues_attack(animation)):
            action.animation = animation
        # Any other new animation, or the same one restarting, ends the attack.
        elif action is not None and (animation != action.animation or frame == 0):
            self._judge(action)
            self.last_attack, self.since_attack = action, 0
            self.action = action = None
        if action is None and Player.is_attack(animation):
            self.action = action = _Action(animation)
            self.events.append("attack_start")
        # Judged when the agent can act again, so the verdict lands on the
        # decision that started the attack.
        if action is not None and frame >= Player.ATTACK_READY_FRAME:
            self._judge(action)

    def take_shaping(self) -> float:
        shaping, self.shaping = self.shaping, 0.0
        self.last_terms, self.terms = self.terms, {}
        return shaping

    def take_damage(self) -> tuple[int, int]:
        """HP the boss and the player lost since the last call."""
        lost = self.boss_lost, self.player_lost
        self.boss_lost = self.player_lost = 0
        return lost


def _distance(a, b):
    if a is None or b is None:
        return None
    return math.hypot(a[0] - b[0], a[2] - b[2])


def _drop(before, after):
    if before is None or after is None:
        return 0
    return max(0, before - after)


class Rewarder:
    """Reward one transition: from the last decision to now.

    Damage is added up frame by frame by ActionTracker.track(). It used to be
    state.prev (the last valid frame) to now, which is the last decision only
    when every valid frame is a decision: with held inputs state.prev moves on
    every held frame, and damage landing on a held frame was never paid (a hit
    registering in the attack recovery, a hit taken in an unlisted hurt
    animation), so returns were off by several points either way."""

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

    def is_player_dead(self, state: State) -> bool:
        return state.player._health == 0

    def is_boss_dead(self, state: State) -> bool:
        killed = (state.boss._health == 0 and state.prev is not None
                  and bool(state.prev.boss._health))
        return bool(state.boss._defeated) or killed

    def calculate_reward(self, state: State, frames: int = 1) -> float:
        self.observe(state)
        boss_lost, player_lost = self.actions.take_damage()
        terms = {"boss_damage": BOSS_DAMAGE_REWARD * boss_lost / self.max_boss_health,
                 "damage_taken": -PLAYER_DAMAGE_PENALTY * player_lost / self.max_player_health,
                 "time": -FRAME_PENALTY * frames}
        self.actions.take_shaping()
        terms.update(self.actions.last_terms)
        if self.is_boss_dead(state):
            terms["victory"] = VICTORY_REWARD
        if self.is_player_dead(state):
            terms["death"] = -DEATH_PENALTY
        return sum(terms.values())
