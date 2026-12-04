"""A stroke setup as a short link fragment (``#rate=48&faults=flathips``), so a link reproduces a stroke.

Only values that differ from the defaults are written. Reading is forgiving: unknown keys, bad numbers and
out-of-range values are ignored, so a stale or hand-edited link never breaks the page. Nothing is stored.
"""

from __future__ import annotations

from dataclasses import fields, replace
from urllib.parse import parse_qsl, urlencode

from long_catch.model import (
    DRILLS,
    FAULTS,
    PULSE_GAP_S,
    PULSE_PULL,
    RHYTHMS,
    SETTING_RANGES,
    StrokeSettings,
    ViewState,
)

MAX_LENGTH = 600  # characters: a longer fragment is not one of ours


def encode(view: ViewState) -> str:
    """The setup in ``view`` as a query string; empty when it is all defaults."""
    defaults = StrokeSettings()
    pairs = [
        (f.name, getattr(view.settings, f.name))
        for f in fields(StrokeSettings)
        if f.name in SETTING_RANGES and getattr(view.settings, f.name) != getattr(defaults, f.name)
    ]
    if view.faults:
        pairs.append(('faults', ','.join(sorted(view.faults))))
    if view.drill != 'off':
        pairs.append(('drill', view.drill))
    if view.rhythm != 'even':
        pairs.append(('rhythm', view.rhythm))
    if view.pulse:
        pairs += [('tap', 1), ('gap', f'{view.pulse_gap:g}'), ('pull', f'{view.pulse_pull:g}')]
    return urlencode(pairs, safe=',')


def decode(fragment: str, base: ViewState | None = None) -> ViewState:
    """The view a link describes, laid over ``base`` (the defaults when omitted); anything unusable is ignored."""
    view = base or ViewState()
    text = fragment.lstrip('#')
    if not text or len(text) > MAX_LENGTH:
        return view
    values: dict[str, int] = {}
    for key, raw in parse_qsl(text, max_num_fields=40):
        if key in SETTING_RANGES:
            low, high = SETTING_RANGES[key]
            try:
                number = int(raw)
            except ValueError:
                continue
            if low <= number <= high:
                values[key] = number
        elif key == 'faults':
            view = replace(view, faults=frozenset(name for name in raw.split(',') if name in FAULTS))
        elif key == 'drill' and raw in DRILLS:
            view = replace(view, drill=raw)
        elif key == 'rhythm' and raw in RHYTHMS:
            view = replace(view, rhythm=raw)
        elif key == 'tap' and raw == '1':
            view = replace(view, pulse=True)
        elif key in ('gap', 'pull'):
            field, (low, high) = ('pulse_gap', PULSE_GAP_S) if key == 'gap' else ('pulse_pull', PULSE_PULL)
            try:
                number = float(raw)
            except ValueError:
                continue
            if low <= number <= high:
                view = replace(view, **{field: number})
    try:
        return replace(view, settings=view.settings.with_values(**values)) if values else view
    except ValueError:
        return view
