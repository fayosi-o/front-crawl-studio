"""Slider specs, the stroke controls and the speed chart: widgets shared by the studio and the race."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from nicegui import ui

from long_catch.model import (
    DRILLS,
    FAULTS,
    PLAYBACK_SPEEDS,
    RHYTHMS,
    SETTING_RANGES,
    StrokeSettings,
)
from long_catch.physics import SpeedCurve


@dataclass(frozen=True, slots=True)
class SliderSpec:
    """Label, unit, tooltip, and optional end-of-range captions for one stroke slider."""

    key: str  # StrokeSettings field name
    label: str
    unit: str
    hint: str
    low: str = ''
    high: str = ''
    step: int = 1


SLIDERS: tuple[SliderSpec, ...] = (
    SliderSpec(
        'rate',
        'Stroke rate',
        ' spm',
        'Hand entries per minute. Lower rates lengthen the underwater path but coast longer between strokes; '
        'higher rates go faster for more effort, and above about 50 spm a weak catch starts to slip.',
    ),
    SliderSpec('catch', 'Catch quality', '%', 'How early and firmly the forearm sets against the water.'),
    SliderSpec(
        'roll',
        'Body roll',
        '°',
        'Peak rotation of the chest about the long axis. About 35–55° costs nothing; flatter or further adds drag.',
    ),
    SliderSpec(
        'hips',
        'Hip turn',
        '°',
        'Extra hip rotation on top of the body roll, so the hips turn further than the chest. The Ocean Walker '
        'stroke powers itself this way, with the shoulders relaxed. A look at the animation only: it does '
        'not change the estimates.',
        'with the chest',
        'hips lead',
    ),
    SliderSpec(
        'lowarm',
        'Arm recovery',
        '%',
        'How high the elbow rides as the arm swings forward over the water. 0% is the usual high bent elbow; '
        'higher keeps the arm low and relaxed with the hand skimming the surface, easier on the shoulder. '
        'A look at the animation only: it does not change the estimates.',
        'high elbow',
        'low and relaxed',
    ),
    SliderSpec(
        'head',
        'Head position',
        '°',
        'Angle of the head from the line of the spine: 0° looks straight down at the floor, and about 0–15° '
        'costs nothing. Lifted to look forward, the hips and legs sink; tucked chin to chest, the head buries '
        'and drives the front end down.',
        'chin tucked',
        'looking forward',
    ),
    SliderSpec(
        'arch',
        'Back arch',
        '°',
        'How far the chest leans up and out from the hips. A few degrees is natural and free; a hollow back '
        'sinks the legs and adds drag, more so at a fast pace.',
        'flat',
        'arched',
    ),
    SliderSpec(
        'glide',
        'Glide length',
        '%',
        'Time spent reaching forward before the catch, not distance in metres. '
        '50% is normal. Longer glides lose more momentum; stroke rate stays unchanged.',
        'earlier catch',
        'longer glide',
    ),
    SliderSpec('slip', 'Slip', '%', 'How much the hand slides through the water instead of holding it.'),
    SliderSpec(
        'width',
        'Pull width',
        '%',
        'Where the hand travels under water: in under the body with the elbow out (power diamond), '
        'or wide of the shoulder with a straighter arm. A hand wide of the shoulder sweeps sideways and holds less.',
        'under body',
        'wide of shoulder',
    ),
    SliderSpec(
        'depth',
        'Stroke depth',
        '%',
        'How deep the hand travels under the body during the pull. A deep, straight arm presses down '
        'before it pushes back; a hand held tight to the body has a short lever.',
        'close to body',
        'deep',
    ),
    SliderSpec(
        'entry',
        'Entry angle',
        '°',
        'How steeply the arm extends after the hand enters.',
        'near surface',
        'toward floor',
    ),
    SliderSpec(
        'drive',
        'Drive balance',
        '%',
        'How much the hips lead and connect the pull. Arm-driven pulls twist the trunk and lose drive.',
        'arm-driven',
        'hip-connected',
    ),
    SliderSpec(
        'core',
        'Core connection',
        '%',
        'How firmly the trunk carries the pull. A loose core lets each pull twist the chest and sag the middle: '
        'the hand slides instead of anchoring and the body gains less. Watch it in Anchor and Cross-body link.',
        'loose',
        'braced',
    ),
    SliderSpec(
        'swing',
        'Rhythm swing',
        '%',
        'The rhythm multiplier: how uneven the chosen Rhythm (in Drills) is. 0 keeps every stroke equal; 100 makes '
        'the long strokes about three times the short ones. Short strokes hurry the catch and slip, long ones '
        'glide and lose momentum, so an uneven rhythm costs pace. Full and Fist drills only.',
        'even',
        'pronounced',
    ),
    SliderSpec(
        'surge',
        'Surge timing',
        '%',
        'When in each stroke the waltz speeds up: low rips through the water early in the stroke, high holds back '
        'and surges right at the finish. Early means more slip; late adds a little push but costs more effort '
        'than it gains. Waltz in the Full and Fist drills.',
        'early',
        'late',
    ),
    SliderSpec(
        'kick',
        'Kick amplitude',
        '%',
        'Kick size. A kick lifts the legs; still legs sink and drag. A six-beat kick adds a little speed '
        'for a lot of effort, and a big kick leaves the streamline.',
        'still legs',
        'strong flutter',
    ),
    SliderSpec(
        'beats',
        'Kick timing',
        '-beat',
        'Kicks per arm cycle. In a two-beat kick each downbeat lands as the opposite hand catches '
        'and snaps the hips onto the next side.',
        '2-beat glide',
        '6-beat drive',
        step=2,
    ),
    SliderSpec(
        'breath',
        'Breathing',
        ' strokes',
        'Hand entries per breath. Odd counts alternate sides (bilateral breathing); '
        'even counts always breathe to the right. With a head lift, every breath costs time.',
        'every 2',
        'every 5',
    ),
    SliderSpec(
        'height',
        'Swimmer height',
        ' cm',
        'Standing height. Longer levers cover more distance per stroke for the same effort. Presets keep it.',
        'shorter',
        'taller',
    ),
)
# Import-time checks that the UI tables stay in step with the model.
assert {spec.key for spec in SLIDERS} == set(SETTING_RANGES)
SLIDER_SPECS = {spec.key: spec for spec in SLIDERS}
MAIN_SLIDERS = ('rate', 'catch', 'slip', 'drive', 'core', 'swing')

ANGLE_LABELS = {'top': 'Top', 'side': 'Side', 'front': 'Front', 'below': 'Below', 'hand': 'Hand'}
TRAIL_LABELS = {'off': 'Off', 'hands': 'Hands', 'feet': 'Feet', 'both': 'Both'}

PLAYBACK_LABELS = {0.25: '¼×', 0.5: '½×', 1.0: '1×'}
assert set(PLAYBACK_LABELS) == set(PLAYBACK_SPEEDS)

FAULT_ICONS = {
    'crossover': 'compare_arrows',
    'samesidekick': 'swap_horiz',
    'overrotation': 'rotate_right',
    'overreach': 'front_hand',
    'flathips': 'horizontal_rule',
    'sinking': 'trending_down',
    'snaking': 'gesture',
    'kneekick': 'directions_bike',
    'rushing': 'fast_forward',
    'headlift': 'arrow_upward',
    'earlyexit': 'exit_to_app',
    'droppedelbow': 'vertical_align_bottom',
    'lopsided': 'balance',
    'earlyroll': 'sync',
    'wristpress': 'back_hand',
    'shoulderreach': 'open_in_full',
    'hipfinish': 'rotate_right',
    'pushdown': 'south',
    'flatpush': 'arrow_back',
    'upsweep': 'north_east',
    'paddles': 'pan_tool',
}
assert set(FAULT_ICONS) == set(FAULTS)

RHYTHM_LABELS = {name: r.label for name, r in RHYTHMS.items()}
DRILL_LABELS = {'off': 'Full', 'catchup': 'Catch-up', 'single': 'One arm', 'fist': 'Fist'}
assert set(DRILL_LABELS) == set(DRILLS)
BRAND = 'Front-crawl stroke explorer'

PACE: tuple[tuple[str, str, str], ...] = (
    ('pace', 'Pace / 100 m', 'Steady-speed time for 100 m, without dives or turns.'),
    ('swolf', 'SWOLF', 'Strokes plus seconds for one 25 m length. Lower is more efficient.'),
    ('speed', 'Speed', 'Average swimming speed.'),
    (
        'effort',
        'Effort',
        'Estimated work rate against an all-out sprint: the push at this pace, hand slip, arm turnover and the kick.',
    ),
)

STATS: tuple[tuple[str, str, str], ...] = (
    ('dps', 'Distance / stroke', 'm/stroke'),
    ('spl', 'Strokes / 25 m', 'Stk/25'),
    ('t25', 'Time / 25 m', 'Time/25'),
    ('carry', 'Momentum carry', 'Carry'),
)


def bounded_number(value: Any, low: float, high: float, step: float = 1) -> float | None:
    """A browser value clamped to [low, high] and snapped to the control's ``step``, or None if it is
    not a finite number. A client can send anything over the socket, not only what the control allows.
    Whole-number bounds and step give an int."""
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(number):
        return None
    return low + step * round((min(high, max(low, number)) - low) / step)


TRACE_W, TRACE_H = 300, 92
TRACE_TOP = 1.6  # m/s at the top of the speed chart, unless a curve peaks higher


def trace_svg(curve: SpeedCurve, reference: SpeedCurve | None = None) -> str:
    """The speed-through-the-stroke chart: a filled curve, the average, stroke ticks and a pinned reference."""
    top = max(TRACE_TOP, 1.1 * curve.high, 1.1 * reference.high if reference else 0.0)

    def path(c: SpeedCurve) -> str:
        pts = [*zip(c.x, c.v, strict=True), (float(c.strokes), c.v[0])]
        return ' '.join(f'{x / c.strokes * TRACE_W:.1f},{TRACE_H - v / top * TRACE_H:.1f}' for x, v in pts)

    def y(speed: float) -> float:
        return TRACE_H - speed / top * TRACE_H

    grid = ''.join(
        f'<line x1="0" x2="{TRACE_W}" y1="{y(g):.1f}" y2="{y(g):.1f}" class="g"/>'
        f'<text x="2" y="{y(g) - 2:.1f}">{g:g} m/s</text>'
        for g in (0.5, 1.0, 1.5)
        if g < top
    )
    tick_x = [i * TRACE_W / curve.strokes for i in range(1, curve.strokes)]
    ticks = ''.join(f'<line x1="{x:.1f}" x2="{x:.1f}" y1="0" y2="{TRACE_H}" class="t"/>' for x in tick_x)
    mean_y = y(curve.mean)
    ref = f'<polyline points="{path(reference)}" class="ref"/>' if reference else ''
    return (
        f'<svg viewBox="0 0 {TRACE_W} {TRACE_H}" role="img" aria-label="Body speed through the stroke">'
        f'{grid}{ticks}<polygon points="0,{TRACE_H} {path(curve)} {TRACE_W},{TRACE_H}" class="fill"/>'
        f'<polyline points="{path(curve)}" class="line"/>{ref}'
        f'<line x1="0" x2="{TRACE_W}" y1="{mean_y:.1f}" y2="{mean_y:.1f}" class="mean"/>'
        f'<line x1="0" x2="0" y1="0" y2="{TRACE_H}" class="lc-trace-marker"/></svg>'
    )


def section_title(text: str) -> ui.label:
    """Small uppercase heading used at the top of each panel card."""
    return ui.label(text).classes('lc-section-title')


def stroke_slider(
    spec: SliderSpec, value: int, on_change: Callable[[Any], None], prefix: str = ''
) -> tuple[ui.slider, ui.label]:
    """Shared stroke control for the studio and the selected race swimmer."""
    lo, hi = SETTING_RANGES[spec.key]
    with ui.element('div').classes('lc-control'):
        with ui.row().classes('lc-control-head'):
            ui.label(spec.label).classes('lc-control-label')
            ui.icon('info_outline').classes('lc-info').tooltip(spec.hint)
            ui.element('div').classes('lc-spacer')
            value_label = ui.label(f'{value}{spec.unit}').classes('lc-value')
        slider = ui.slider(min=lo, max=hi, step=spec.step, value=value, on_change=lambda e: on_change(e.value)).props(
            f'aria-label="{prefix}{spec.label}"'
        )
        if spec.low:
            with ui.row().classes('lc-control-range'):
                ui.label(spec.low)
                ui.label(spec.high)
    return slider, value_label


def stroke_controls(
    settings: StrokeSettings, on_change: Callable[[SliderSpec, Any], None], prefix: str = ''
) -> tuple[dict[str, ui.slider], dict[str, ui.label]]:
    """Keep the main pace controls visible and group detailed stroke settings."""
    sliders, values = {}, {}

    def build(spec: SliderSpec) -> None:
        sliders[spec.key], values[spec.key] = stroke_slider(
            spec, getattr(settings, spec.key), lambda value: on_change(spec, value), prefix
        )

    for spec in SLIDERS:
        if spec.key in MAIN_SLIDERS:
            build(spec)
    caption = 'Glide, roll, head, arch, width, depth, entry, kick, breathing and height'
    with ui.expansion('Motion details', caption=caption).classes('lc-motion-details w-full'):
        for spec in SLIDERS:
            if spec.key not in MAIN_SLIDERS:
                build(spec)
    return sliders, values


def change_text(settings: StrokeSettings, changes: tuple[tuple[str, int], ...]) -> str:
    """Describe setting changes as 'Slip 8% → 0%'."""
    parts = []
    for key, value in changes:
        spec = SLIDER_SPECS[key]
        parts.append(f'{spec.label} {getattr(settings, key)}{spec.unit} → {value}{spec.unit}')
    return ', '.join(parts)


def icon_button(icon: str, tooltip: str, on_click) -> ui.button:
    """Round icon-only button; the tooltip doubles as its accessible name."""
    button = ui.button(icon=icon, on_click=on_click).props(f'flat round dense aria-label="{tooltip}"')
    button.tooltip(tooltip)
    return button


def enable(element: ui.element, enabled: bool) -> None:
    """Toggle Quasar's ``disable`` prop."""
    if enabled:
        element.props(remove='disable')
    else:
        element.props('disable')
