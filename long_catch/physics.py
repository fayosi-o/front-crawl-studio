"""Speed through the stroke: a small time-stepped simulation of the body, driven by the model's own numbers.

``estimate_metrics`` gives each setup's average speed in closed form. This module spends that average on
the clock: every hand's drive is a pulse of thrust, the body coasts against quadratic drag in between, and
the pulse height is solved so the simulated average equals the estimate. The result is the speed curve the
studio draws under the stroke, so a long glide, a hurried catch or a waltz surge shows up as a dip or a peak
instead of only as a number. Pure Python, UI-free.
"""

from __future__ import annotations

import functools
import math
from dataclasses import dataclass

from long_catch.model import (
    GLIDE_DECAY_S,
    PROFILE_STEP,
    PULL_START,
    StrokeSettings,
    body_drag,
    clamp,
    drive_seconds,
    estimate_metrics,
    path_length,
)

STEP_S = 1 / 80  # integration step
SAMPLES = 24  # points drawn per stroke
PULSE_SKEW = (1.8, 1.6)  # Beta shape of one hand's thrust: it builds through the pull and peaks in the push


@dataclass(frozen=True, slots=True)
class SpeedCurve:
    """Speed over one repeating group of strokes."""

    x: tuple[float, ...]  # position in the group, in strokes (0 to the group size)
    v: tuple[float, ...]  # metres per second
    strokes: int  # strokes in the group
    seconds: tuple[float, ...]  # how long each sample's stretch of the group lasts

    @property
    def mean(self) -> float:
        """Time-weighted average speed, which is the estimate's speed."""
        return sum(v * t for v, t in zip(self.v, self.seconds, strict=True)) / sum(self.seconds)

    @property
    def low(self) -> float:
        return min(self.v)

    @property
    def high(self) -> float:
        return max(self.v)

    @property
    def swing(self) -> float:
        """Peak minus trough as a share of the mean: how much the body speeds up and slows down."""
        return (self.high - self.low) / self.mean


def _pulse(x: float) -> float:
    """One hand's thrust at share ``x`` of its drive (0 to 1), peaking at 1 near the push."""
    if not 0.0 < x < 1.0:
        return 0.0
    a, b = PULSE_SKEW
    peak = ((a - 1) / (a + b - 2)) ** (a - 1) * ((b - 1) / (a + b - 2)) ** (b - 1)
    return x ** (a - 1) * (1.0 - x) ** (b - 1) / peak


def surge_rate(share: float, late: float, at: float) -> float:
    """How much faster the hand moves at ``share`` of the stroke: the waltz's speed-up, mean 1 (see the engine)."""
    return 1.0 + late * math.sin(2.0 * math.pi * (share - (at - 0.25)))


@functools.cache
def speed_curve(
    settings: StrokeSettings,
    faults: frozenset[str] = frozenset(),
    rhythm: tuple[float, ...] = (1.0,),
    surge: tuple[float, float] = (0.0, 0.8),
    pull: float = 1.0,
) -> SpeedCurve:
    """The body's speed through one group of strokes, with the same average as ``estimate_metrics``.

    ``pull`` above 1 (the tap stroke) squeezes each hand's drive into a shorter, sharper pulse.
    """
    target = estimate_metrics(settings, faults, rhythm, surge, pull).speed
    late, at = surge
    stroke_s = 60.0 / settings.rate
    durations = [stroke_s * d for d in rhythm]
    starts = [sum(durations[:i]) for i in range(len(durations))]
    period = sum(durations)
    early, rushed = 'earlyexit' in faults, 'rushing' in faults
    drives = [
        min(drive_seconds(path_length(settings.rate / d), early, rushed) / pull, 1.6 * dur)
        for d, dur in zip(rhythm, durations, strict=True)
    ]
    # Coasting against quadratic drag: the stroke model's glide decay, scaled for the body's own drag.
    drag = body_drag(settings, faults, target)
    k = 1.0 / (GLIDE_DECAY_S * (1.0 - clamp(drag, 0.0, 0.9)) ** 2 * target)
    steps = max(8, math.ceil(period / STEP_S))
    h = period / steps

    def thrust(t: float) -> float:
        total = 0.0
        for start, dur, drive in zip(starts, durations, drives, strict=True):
            # The hand starts its pull PULL_START of the way through its own two-stroke cycle.
            offset = PULL_START * 2.0 * dur
            for lap in (-1.0, 0.0):
                x = (t - start - offset + lap * period) / drive
                if 0.0 < x < 1.0:
                    share = (t - start + lap * period) / dur
                    total += _pulse(x) * (surge_rate(share, late, at) if late > 0.0 else 1.0)
        return total

    forces = [thrust((i + 0.5) * h) for i in range(steps)]

    def run(scale: float) -> list[float]:
        v, trace = target, []
        for _ in range(3):  # settle into the repeating pattern, keep the last pass
            trace = []
            for f in forces:
                v = max(0.05, v + (scale * f - k * v * v) * h)
                trace.append(v)
        return trace

    low, high = 0.0, 40.0 * k * target * target * period / max(sum(drives), 1e-9)
    for _ in range(40):
        mid = (low + high) / 2.0
        if sum(run(mid)) / steps < target:
            low = mid
        else:
            high = mid
    trace = run((low + high) / 2.0)
    xs, vs, ts = [], [], []
    for i, (start, dur) in enumerate(zip(starts, durations, strict=True)):
        for j in range(SAMPLES):
            index = min(steps - 1, int((start + dur * j / SAMPLES) / h))
            xs.append(i + j / SAMPLES)
            vs.append(trace[index])
            ts.append(dur / SAMPLES)
    return SpeedCurve(tuple(xs), tuple(vs), len(durations), tuple(ts))


# --- Races: dive, turns, free swimming and fatigue ---------------------------------------------------------------
POOL_M = 25  # length of the pool: a wall every 25 m
DIVE_SPEED = 2.8  # m/s as a 180 cm swimmer leaves the block and enters the water
PUSH_SPEED = 2.0  # m/s off the wall after a turn
UNDERWATER_S = 3.5  # seconds for a kicking streamline's speed to halve, at a mid kick and the default stroke's speed
REFERENCE_SPEED = 0.94  # m/s of the default stroke
ELITE_SPEED = 1.9  # m/s at which a swimmer dives and pushes off at DIVE_SPEED and PUSH_SPEED
BREAKOUT_RATIO = 1.08  # the swimmer surfaces when the streamline has slowed to this times the swimming speed
BREAKOUT_MAX_M = 14.0  # the rules' limit, from the start or a turn
TURN_S = 0.9  # time the swimmer spends at the wall tucking, rotating and pushing off before any progress
FATIGUE = 0.07  # share of speed lost over 100 m at an all-out effort
FATIGUE_FROM = 0.35  # effort below which a swimmer does not slow over a race


@dataclass(frozen=True, slots=True)
class RaceProfile:
    """One swimmer's race: distance, the speed while streamlined (0 when swimming) and the pace, every 0.1 s."""

    metres: tuple[float, ...]
    streamline: tuple[float, ...]  # m/s while diving, pushing off or rotating at the wall; 0 while swimming strokes
    pace: tuple[float, ...]  # share of the stroke speed kept, after fatigue
    finish: float
    splits: tuple[float, ...]  # time at each pool length, ending with the finish
    start_s: float = 0.0  # seconds lost off the dive against steady swimming at the estimate speed
    turns_s: float = 0.0  # the same for every wall: rotation, push-off and underwater kick
    fatigue_s: float = 0.0  # the rest of the gap, so the three sum to finish - distance / speed
    length_pace: tuple[float, ...] = ()  # average m/s over each pool length, wall time included

    def distance_at(self, seconds: float) -> float:
        i = min(len(self.metres) - 1, max(0.0, seconds / PROFILE_STEP))
        lo = int(i)
        hi = min(lo + 1, len(self.metres) - 1)
        return self.metres[lo] + (self.metres[hi] - self.metres[lo]) * (i - lo)


def _underwater_time_constant(settings: StrokeSettings, speed: float) -> float:
    """Seconds for a streamline's speed to halve: a harder kick sustains it, and a faster swimmer has a better one."""
    return UNDERWATER_S * (0.7 + 0.6 * settings.kick / 100) * (speed / REFERENCE_SPEED) ** 1.5


@functools.cache
def race_profile(
    settings: StrokeSettings,
    faults: frozenset[str],
    rhythm: tuple[float, ...],
    surge: tuple[float, float],
    distance: int,
) -> RaceProfile:
    """The swim of ``distance`` metres from a dive: kicked underwater to a breakout, strokes, wall pushes and fatigue.

    The stroke speed is the estimate's; the dive and each push-off start fast and slow down by a kicking
    streamline's hyperbola until they match the swimming speed, as the rules allow no more than 14 m.
    A swimmer working harder than ``FATIGUE_FROM`` loses up to ``FATIGUE`` of their speed per 100 m.
    """
    m = estimate_metrics(settings, faults, rhythm, surge)
    speed, tau = m.speed, _underwater_time_constant(settings, m.speed)
    scale = (settings.height / 180.0) ** 0.5 * (speed / ELITE_SPEED) ** 0.5
    fatigue = FATIGUE * clamp((m.effort - FATIGUE_FROM) / (1.0 - FATIGUE_FROM), 0.0, 1.0)
    h = PROFILE_STEP / 4.0
    metres, stream, pace, splits = [0.0], [DIVE_SPEED * scale], [1.0], []
    t = d = 0.0
    mode, v0, since, start, wait, next_wall = 'under', DIVE_SPEED * scale, 0.0, 0.0, 0.0, float(POOL_M)
    step = 0
    start_s = turns_s = 0.0
    dived = False
    while d < distance and t < 1200.0:
        v = 0.0
        d0 = d
        if mode == 'under':
            v = v0 / (1.0 + since / tau)
            since += h
            if v <= BREAKOUT_RATIO * speed or d - start >= BREAKOUT_MAX_M:
                mode = 'swim'
        elif mode == 'turn':
            wait -= h
            if wait <= 0.0:
                mode, v0, since, start = 'under', PUSH_SPEED * scale, 0.0, d
        else:
            v = speed * (1.0 - fatigue * min(1.0, d / 100.0))
        d += v * h
        t += h
        if mode in ('under', 'turn'):
            lost = h - (d - d0) / speed
            if dived:
                turns_s += lost
            else:
                start_s += lost
        if mode == 'swim' and d >= next_wall - 1e-9 and d < distance:
            splits.append(t)
            d, mode, wait, dived = next_wall, 'turn', TURN_S, True
            next_wall += POOL_M
        step += 1
        if step % 4 == 0:
            metres.append(min(d, float(distance)))
            stream.append(v if mode == 'under' else 0.0)
            pace.append(1.0 - fatigue * min(1.0, d / 100.0))
    finish = t
    splits.append(finish)
    metres[-1] = float(distance)  # the last sample is the wall, not a tenth of a metre short
    edges = [min(float(distance), k * float(POOL_M)) for k in range(len(splits) + 1)]
    length_pace = tuple(
        (edges[i + 1] - edges[i]) / (splits[i] - (splits[i - 1] if i else 0.0)) for i in range(len(splits))
    )
    fatigue_s = finish - distance / speed - start_s - turns_s
    return RaceProfile(
        tuple(metres), tuple(stream), tuple(pace), finish, tuple(splits), start_s, turns_s, fatigue_s, length_pace
    )
