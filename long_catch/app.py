"""NiceGUI page: stage overlays, transport controls, and the settings panel."""

from __future__ import annotations

import json
from dataclasses import replace
from itertools import pairwise
from typing import Any

from nicegui import ui

from long_catch.auth import hosted
from long_catch.controls import (
    ANGLE_LABELS,
    BRAND,
    DRILL_LABELS,
    FAULT_ICONS,
    PACE,
    PLAYBACK_LABELS,
    RHYTHM_LABELS,
    STATS,
    TRAIL_LABELS,
    SliderSpec,
    bounded_number,
    change_text,
    enable,
    icon_button,
    section_title,
    stroke_controls,
    trace_svg,
)
from long_catch.engine import BrowserEngine, engine_script
from long_catch.model import (
    BEST_PULSE_GAP,
    BEST_PULSE_PULL,
    BEST_PULSE_WIDTH,
    DRILLS,
    FAULTS,
    PHASE_LABELS,
    PRESETS,
    PULSE_GAP_S,
    PULSE_PULL,
    RHYTHMS,
    SETTING_RANGES,
    TRAIL_SECONDS,
    Advice,
    Metrics,
    Phase,
    StrokeSettings,
    ViewState,
    advice,
    felt_load,
    format_duration,
    hand_area,
    matching_preset,
    path_length,
    preset_for,
    timeline_boundaries,
)
from long_catch.physics import SpeedCurve, speed_curve
from long_catch.race_ui import RaceMode
from long_catch.share import decode, encode
from long_catch.swimmer import SwimmerBuilder
from long_catch.theme import PALETTE, stylesheet

STEP = 0.05  # fraction of a cycle moved by each step button or arrow key
TRAIL_STEP = 0.5  # seconds per notch of the trail-length slider
NARROW_SEGMENT = 0.05  # timeline segments shorter than this share of the cycle hide their label


class LongCatchPage:
    """One client's page. Python owns the settings; the browser engine owns the live phase."""

    def __init__(self) -> None:
        self.view = ViewState()
        self.engine = BrowserEngine()
        self.scene_ids: dict = {}
        self.sliders: dict[str, ui.slider] = {}
        self.slider_values: dict[str, ui.label] = {}
        self.stats: dict[str, ui.label] = {}
        self.preset_buttons: dict[str, ui.button] = {}
        self.fault_buttons: dict[str, ui.button] = {}
        self._fault_layout: frozenset[str] | None = None
        self.pace: dict[str, ui.label] = {}
        self.trace_ref: SpeedCurve | None = None
        self._trace_key: tuple | None = None
        self._advice_layout: tuple[tuple[Advice, ...], StrokeSettings] | None = None
        self.segments: list[ui.element] = []
        self._applying_preset = False
        self._segment_layout: tuple[float, ...] = ()
        self.second_view: ui.scene_view | None = None
        # Last-rendered layouts; renderers skip DOM work when nothing changed.
        self._view_layout: tuple | None = None
        self.pinned = False
        self.dock_shown = True
        self.race: RaceMode | None = None
        self._link = ''  # the fragment the address bar carries now (see _sync_link)

    # ---- layout -------------------------------------------------------------------------------

    def build(self) -> None:
        """Create the whole page: inline styles and engine, 3D stage, and side panel."""
        ui.add_head_html(stylesheet())
        ui.add_body_html(engine_script())
        ui.colors(primary=PALETTE.hold)
        with ui.element('header').classes('lc-header') as self.header:
            with ui.tabs(value='studio', on_change=lambda e: self.switch_mode(e.value)).classes('lc-mode-tabs'):
                ui.tab('studio', label='Stroke studio', icon='accessibility_new').props('aria-label="Stroke studio"')
                ui.tab('race', label='Race', icon='sports_score').props('aria-label="Race"')
            with ui.element('section').classes('lc-estimates').props('aria-label="Stroke estimates"'):
                with ui.element('div').classes('lc-estimate-context'):
                    self.estimate_title = ui.label().classes('lc-section-title')
                    with ui.element('div').classes('lc-hold') as self.hold_banner:
                        self.hold_icon = ui.icon('check_circle')
                        self.hold_text = ui.label()
                with ui.element('div').classes('lc-stats'):
                    for key, caption, short in STATS:
                        with ui.element('div').classes('lc-stat').props(f'title="{caption}"'):
                            self.stats[key] = ui.label().classes('lc-stat-value')
                            with ui.element('div').classes('lc-stat-caption'):
                                ui.label(caption).classes('lc-caption-full')
                                ui.label(short).classes('lc-caption-short').props('aria-hidden=true')
        with ui.element('div').classes('lc-root lc-studio') as self.studio:
            self._build_stage()
            self._build_panel()
        self.race_space = ui.element('div').classes('lc-root lc-race')
        self.race_space.set_visibility(False)
        self._render()

    def switch_mode(self, mode: str) -> None:
        """Retain the studio intact; build the two race scenes only on first use."""
        racing = mode == 'race'
        self.header.classes(add='lc-header-race') if racing else self.header.classes(remove='lc-header-race')
        self.studio.set_visibility(not racing)
        self.studio.client.run_javascript('window.scrollTo(0, 0)')  # the other tab may have been scrolled down the page
        self.race_space.set_visibility(racing)
        self.scene.props(f'fps={1 if racing else 60}')
        if self.second_view is not None:
            self.second_view.props(f'fps={60 if not racing and self.view.split else 1}')
        self.engine.set_active(not racing)
        if racing and self.race is None:
            with self.race_space:
                self.race = RaceMode(lambda: self.view, self._render_stats)
                self.race.build()
            self.race.start()
        elif self.race is not None:
            self.race.set_active(racing)
            if racing:
                self.race._render_editor()
        if not racing:
            self._render_stats(self.view.metrics())

    def _build_stage(self) -> None:
        """3D scene (plus a hidden second pane for split view) and the HUD overlays."""
        with ui.element('div').classes('lc-stage'):
            with ui.element('div').classes('lc-views') as self.views:
                with ui.element('div').classes('lc-view'):
                    self.scene = ui.scene(
                        width=900,
                        height=700,
                        grid=False,
                        background_color=PALETTE.background,
                        fps=60,
                        camera=ui.scene.perspective_camera(fov=42),
                    )
                    with self.scene:
                        self.scene_ids = SwimmerBuilder().build()
                    self.scene.move_camera(0.6, -2.3, 0.3, -0.1, 0, -0.22, duration=0)
                    ui.label('Orbit view').classes('lc-view-label')
                with ui.element('div').classes('lc-view lc-view-second') as self.second_pane:
                    self.angle_label = ui.label().classes('lc-view-label')

            with ui.element('div').classes('lc-hud-top'):
                with ui.element('div').classes('lc-glass lc-brand'):
                    self.brand = ui.label(BRAND).classes('lc-subtitle')
                    with ui.row().classes('lc-legend'):
                        for css, text in (('hold', 'holding'), ('slip', 'slipping')):
                            with ui.element('span').classes('lc-legend-item'):
                                ui.element('span').classes(f'lc-dot lc-dot-{css}')
                                ui.label(text)
                with ui.element('div').classes('lc-glass lc-arms'):
                    for side in ('right', 'left'):
                        with ui.element('div').classes('lc-arm'):
                            ui.label(f'{side.title()} arm').classes('lc-arm-side')
                            # The engine rewrites this text and the load bar every frame.
                            ui.label(Phase.ENTRY.label).classes(f'lc-arm-phase lc-arm-{side}')
                            with ui.element('div').classes(f'lc-load lc-load-{side}').props('aria-hidden=true'):
                                ui.label('Load').classes('lc-load-label')
                                with ui.element('div').classes('lc-load-track'):
                                    ui.element('div').classes('lc-load-fill')
                # Anchor view only: the engine fills these two bars and the verdict every frame.
                with ui.element('div').classes('lc-glass lc-anchor-card').props('aria-hidden=true'):
                    ui.label('Hand vs body, through the water').classes('lc-anchor-title')
                    for key, text in (('body', 'Body'), ('hand', 'Hand')):
                        with ui.element('div').classes(f'lc-anchor-row lc-anchor-{key}'):
                            ui.label(text).classes('lc-anchor-name')
                            with ui.element('div').classes('lc-load-track'):
                                ui.element('div').classes('lc-anchor-fill')
                            ui.label('').classes('lc-anchor-value')
                    ui.label('').classes('lc-anchor-verdict')
            with ui.element('div').classes('lc-camera-hint'):
                ui.label('Drag to orbit / scroll to zoom').classes('lc-hint-mouse')
                ui.label('Drag to orbit / pinch to zoom').classes('lc-hint-touch')
            self._build_transport()
            self.dock_button = self._icon_button('expand_more', 'Hide / show controls (H)', self.toggle_dock)
            self.dock_button.classes('lc-glass lc-dock-toggle').props('aria-pressed=true')

    def _build_transport(self) -> None:
        """Bottom dock: phase timeline, step and play buttons, speed, and camera reset.

        The engine finds these elements by their ``lc-*`` classes to drive the
        timeline marker and cycle percentage, and to wire up shortcuts.
        """
        with ui.element('div').classes('lc-glass lc-dock'):
            with (
                ui.element('div')
                .classes('lc-timeline')
                .props(
                    'role=slider tabindex=0 aria-label="Right-arm cycle" aria-valuemin=0 aria-valuemax=100 '
                    'aria-valuenow=0 title="Drag to inspect; arrow keys step, Home/End seek"'
                )
            ):
                for index, label in enumerate(PHASE_LABELS.values()):
                    with ui.element('div').classes(f'lc-seg lc-seg-{index}') as segment:
                        ui.label(label.split(' ')[0])
                    self.segments.append(segment)
                ui.element('div').classes('lc-timeline-marker')
            with ui.element('div').classes('lc-transport'):
                self.step_back = self._icon_button('chevron_left', 'Step back 5% (←)', lambda: self.step(-STEP))
                self.step_back.classes('lc-step-back')
                self.play_button = ui.button(icon='pause', on_click=self.toggle_play).props('round unelevated')
                self.play_button.classes('lc-play').tooltip('Play / pause (Space)')
                self.step_forward = self._icon_button('chevron_right', 'Step forward 5% (→)', lambda: self.step(STEP))
                self.step_forward.classes('lc-step-forward')
                ui.label('0%').classes('lc-cycle')
                ui.element('div').classes('lc-spacer')
                ui.toggle(PLAYBACK_LABELS, value=self.view.playback, on_change=lambda e: self.update(playback=e.value))
                self.pin_button = self._icon_button('push_pin', 'Pin swimmer while scrolling (P)', self.toggle_pin)
                self.pin_button.classes('lc-pin-toggle').props('aria-pressed=false')
                reset = self._icon_button('center_focus_strong', 'Reset camera (C)', self.engine.reset_camera)
                reset.classes('lc-reset-camera')

    def toggle_dock(self) -> None:
        """Hide the playback dock for an unobstructed view; shortcuts keep working."""
        self.dock_shown = not self.dock_shown
        if self.dock_shown:
            self.studio.classes(remove='lc-dock-hidden')
        else:
            self.studio.classes(add='lc-dock-hidden')
        icon = 'expand_more' if self.dock_shown else 'expand_less'
        self.dock_button.props(f'icon={icon} aria-pressed={str(self.dock_shown).lower()}')

    def toggle_pin(self) -> None:
        """Keep the swimmer on screen while the settings scroll beneath it (stacked layout)."""
        self.pinned = not self.pinned
        if self.pinned:
            self.studio.classes(add='lc-pinned')
            self.pin_button.classes(add='lc-active')
        else:
            self.studio.classes(remove='lc-pinned')
            self.pin_button.classes(remove='lc-active')
        self.pin_button.props(f'aria-pressed={str(self.pinned).lower()}')
        self.engine.fit()

    _icon_button = staticmethod(icon_button)

    def _build_panel(self) -> None:
        """Right-hand settings panel, one card per group of controls."""
        with ui.element('div').classes('lc-panel'):
            with ui.element('div').classes('lc-card'):
                with ui.row().classes('lc-card-head'):
                    section_title('Presets')
                    self.preset_badge = ui.label().classes('lc-badge')
                with ui.element('div').classes('lc-presets'):
                    for number, name in enumerate(PRESETS, start=1):
                        button = ui.button(name, on_click=lambda n=name: self.apply_preset(n), color=None)
                        button.props('flat no-caps').classes(f'lc-preset lc-preset-{number}')
                        button.tooltip(f'Shortcut: {number}')
                        self.preset_buttons[name] = button

            with ui.element('div').classes('lc-card'):
                section_title('Stroke')
                self.sliders, self.slider_values = stroke_controls(self.view.settings, self.on_slider)

            self._build_faults()
            self._build_coach()
            self._build_drills()

            self._build_view()

    def _build_view(self) -> None:
        """View card: split-view switch, second camera angle, and ghost-trail controls."""
        with ui.element('div').classes('lc-card'):
            with ui.row().classes('lc-card-head'):
                section_title('View')
                split = ui.switch('Split view', on_change=lambda e: self.set_switch('split', e.value))
                split.classes('lc-split-toggle').tooltip('Shortcut: V')
            self.angle_toggle = ui.toggle(
                ANGLE_LABELS, value=self.view.angle, on_change=lambda e: self.update(angle=e.value)
            )
            self.angle_toggle.props('no-caps spread unelevated').classes('lc-segmented').tooltip('Second camera angle')
            with ui.element('div').classes('lc-control'):
                with ui.row().classes('lc-control-head'):
                    ui.label('Ghost trail').classes('lc-control-label')
                    ui.icon('info_outline').classes('lc-info').tooltip(
                        'A fading smoke trail behind the fingertips and toes that drifts back with the water.'
                    )
                trail = ui.toggle(TRAIL_LABELS, value=self.view.trail, on_change=lambda e: self.update(trail=e.value))
                trail.props('no-caps spread unelevated').classes('lc-segmented')
            with ui.element('div').classes('lc-control'):
                with ui.row().classes('lc-control-head'):
                    ui.label('Trail length').classes('lc-control-label')
                    ui.element('div').classes('lc-spacer')
                    self.trail_value = ui.label().classes('lc-value')
                lo, hi = TRAIL_SECONDS
                self.trail_slider = ui.slider(
                    min=lo,
                    max=hi,
                    step=TRAIL_STEP,
                    value=self.view.trail_seconds,
                    on_change=lambda e: self.set_trail_seconds(e.value),
                ).props('aria-label="Trail length"')
                with ui.row().classes('lc-control-range'):
                    ui.label('short wisp')
                    ui.label('long trail')
            pressure = ui.switch(
                'Water pressure', value=self.view.pressure, on_change=lambda e: self.set_switch('pressure', e.value)
            )
            pressure.classes('lc-pressure-toggle').tooltip(
                'Simulated pressure: clouds build where the palm, forearm and feet load the water, '
                'are pushed backward, and dissipate. Slipping hands build little.'
            )
            chain = ui.switch(
                'Cross-body link', value=self.view.chain, on_change=lambda e: self.set_switch('chain', e.value)
            )
            chain.classes('lc-chain-toggle').tooltip(
                'The diagonal chain from each shoulder to the opposite hip: it loads as that hand catches and '
                'snaps as the hips turn. Teal when the arm, core and opposite kick work as one line; red when '
                'the link breaks.'
            )
            forces = ui.switch(
                'Force arrows', value=self.view.forces, on_change=lambda e: self.set_switch('forces', e.value)
            )
            forces.classes('lc-forces-toggle').tooltip(
                'What each hand pushes the body forward with (teal) or drags it back with (red), and the drag '
                'on the body. A slipping hand or a loose core shrinks the teal arrow.'
            )
            keep = ui.switch(
                'Keep anchor pins',
                value=self.view.anchor_keep,
                on_change=lambda e: self.set_switch('anchor_keep', e.value),
            )
            keep.classes('lc-keep-toggle').tooltip(
                "Leave each stroke's pin in the water, coloured by how far the hand slid, so you can watch the body "
                'swim past a line of anchors and compare one stroke with the next.'
            )
            focus = ui.switch(
                'Catch focus', value=self.view.catch_focus, on_change=lambda e: self.set_switch('catch_focus', e.value)
            )
            focus.classes('lc-focus-toggle').tooltip(
                "Slows the stroke through each hand's catch and early pull, zooms in on the catching arm and "
                'shows the forearm against vertical: teal when the elbow stays high, red as it drops.'
            )
            turns = ui.switch(
                'Flip turns', value=self.view.turns, on_change=lambda e: self.set_switch('turns', e.value)
            )
            turns.classes('lc-turns-toggle').tooltip(
                'A pool wall every 25 m: the swimmer tucks, somersaults, plants the feet and pushes off on the back, '
                'rolling to face down in the streamline.'
            )
            anchor = ui.switch('Anchor', value=self.view.anchor, on_change=lambda e: self.set_switch('anchor', e.value))
            anchor.classes('lc-anchor-toggle').tooltip(
                'A pin fixed in the water where each hand catches, with a line to the hand. A held catch keeps '
                'the hand on the pin while the body is pulled past it (teal); a slipping hand slides back off '
                'the pin and the line stretches (red).'
            )
            flow = ui.switch('Water flow', value=self.view.flow, on_change=lambda e: self.set_switch('flow', e.value))
            flow.classes('lc-flow-toggle').tooltip(
                'Watch the water at each hand: a hand that holds carries it back in teal; a slipping hand lets it '
                'spill off to the side in red.'
            )

    def _build_faults(self) -> None:
        """Fault chips that toggle on click, a Clear button, and a list of coaching cues."""
        with ui.element('div').classes('lc-card'):
            with ui.row().classes('lc-card-head'):
                section_title('Stroke faults & form')
                with ui.row().classes('items-center gap-1'):
                    self.fault_badge = ui.label().classes('lc-badge')
                    self.clear_faults = ui.button('Clear', on_click=lambda: self.update(faults=frozenset()), color=None)
                    self.clear_faults.props('flat dense no-caps').classes('lc-clear')
            for kind, title in (('fault', None), ('form', 'Good form'), ('kit', 'Equipment')):
                if title:
                    ui.label(title).classes('lc-form-title')
                with ui.element('div').classes('lc-faults'):
                    self._build_fault_buttons(kind)
            self.cues = ui.element('div').classes('lc-cues')

    def _build_fault_buttons(self, kind: str) -> None:
        """The chips for the faults, the good-form cues that fix them, or the training equipment."""
        for key, fault in FAULTS.items():
            if kind != ('kit' if fault.kit else 'form' if fault.good else 'fault'):
                continue
            button = ui.button(
                fault.label, icon=FAULT_ICONS[key], on_click=lambda k=key: self.toggle_fault(k), color=None
            )
            button.props(f'flat no-caps aria-pressed=false aria-label="{fault.label}"')
            button.classes(f'lc-fault lc-fault-{key}').tooltip(fault.hint)
            self.fault_buttons[key] = button

    def _build_coach(self) -> None:
        """Pace summary and the ranked changes that would save the most time at this rate."""
        with ui.element('div').classes('lc-card lc-coach').props('aria-label="Fix first"'):
            with ui.row().classes('lc-card-head'):
                section_title('Fix first')
                ui.label('same rate').classes('lc-badge').tooltip(
                    'Suggestions keep the stroke rate; rate is a pacing choice, so only technique is ranked.'
                )
            with ui.element('div').classes('lc-pace'):
                for key, caption, hint in PACE:
                    with ui.element('div').classes('lc-pace-item').props(f'title="{hint}"'):
                        self.pace[key] = ui.label().classes('lc-pace-value')
                        ui.label(caption).classes('lc-stat-caption')
            with ui.element('div').classes('lc-trace-card'):
                with ui.row().classes('lc-card-head'):
                    ui.label('Speed through the stroke').classes('lc-form-title')
                    self.trace_pin = ui.button('Pin', on_click=self.pin_trace, color=None)
                    self.trace_pin.props('flat dense no-caps').classes('lc-clear').tooltip('Pin this curve to compare')
                self.trace = ui.html('', sanitize=False).classes('lc-trace')
                self.trace_text = ui.label().classes('lc-trace-text')
            self.advice_list = ui.element('div').classes('lc-advice').props('aria-live=polite')

    def _build_drills(self) -> None:
        """Drill picker: the swimmer demonstrates a practice pattern; estimates stay on the full stroke."""
        with ui.element('div').classes('lc-card'):
            section_title('Drills')
            drill = ui.toggle(DRILL_LABELS, value=self.view.drill, on_change=lambda e: self.update(drill=e.value))
            drill.props('no-caps spread unelevated').classes('lc-segmented lc-drill-toggle')
            self.drill_hint = ui.label().classes('lc-drill-hint')
            section_title('Rhythm')
            rhythm = ui.toggle(RHYTHM_LABELS, value=self.view.rhythm, on_change=lambda e: self.update(rhythm=e.value))
            rhythm.props('no-caps spread unelevated').classes('lc-segmented lc-rhythm-toggle')
            self.rhythm_hint = ui.label().classes('lc-drill-hint')
            self._build_pulse()

    def _build_pulse(self) -> None:
        """Tap stroke: a long glide, then one fast pull on demand (the Stroke button or T)."""
        with ui.row().classes('lc-control-head items-center'):
            self.pulse_switch = ui.switch(
                'Tap stroke', value=self.view.pulse, on_change=lambda e: self.set_switch('pulse', e.value)
            )
            ui.element('div').classes('lc-spacer')
            best = ui.button('Best', on_click=self.apply_best_pulse).props('flat no-caps dense')
            best.tooltip(
                'Fewest strokes at about normal speed: 2.5 s gap, full 2× pull, narrow width. Costs near-sprint effort.'
            )
            tap = ui.button('Stroke', icon='touch_app').props('unelevated no-caps dense').classes('lc-tap')
            tap.on('click', js_handler='() => window.LongCatch && window.LongCatch.tapStroke()')
            self.pulse_tap = tap
        self.pulse_sliders: dict[str, tuple[ui.slider, ui.label, str]] = {}
        specs = (
            ('pulse_gap', 'Gap between strokes', PULSE_GAP_S, 0.5, 's', 'quick', 'long glide'),
            ('pulse_pull', 'Pull speed', PULSE_PULL, 0.1, '×', 'normal', 'rip it'),
        )
        for key, label, (lo, hi), step, unit, low_text, high_text in specs:
            with ui.element('div').classes('lc-control'):
                with ui.row().classes('lc-control-head'):
                    ui.label(label).classes('lc-control-label')
                    ui.element('div').classes('lc-spacer')
                    value = ui.label().classes('lc-value')
                slider = ui.slider(
                    min=lo,
                    max=hi,
                    step=step,
                    value=getattr(self.view, key),
                    on_change=lambda e, k=key, r=(lo, hi, step): self.set_pulse(k, e.value, r),
                ).props(f'aria-label="{label}"')
                with ui.row().classes('lc-control-range'):
                    ui.label(low_text)
                    ui.label(high_text)
            self.pulse_sliders[key] = (slider, value, unit)
        self.pulse_hint = ui.label().classes('lc-drill-hint')

    def apply_best_pulse(self) -> None:
        """The tap stroke that matches a normal stroke's speed with the fewest strokes (see the model's search)."""
        settings = self.view.settings.with_values(width=BEST_PULSE_WIDTH)
        self._move_sliders(settings)
        self.pulse_switch.value = True
        for key, value in (('pulse_gap', BEST_PULSE_GAP), ('pulse_pull', BEST_PULSE_PULL)):
            self.pulse_sliders[key][0].value = value
        self.update(settings=settings, pulse=True, pulse_gap=BEST_PULSE_GAP, pulse_pull=BEST_PULSE_PULL)

    def set_pulse(self, key: str, raw: Any, bounds: tuple[float, float, float]) -> None:
        """Tap-stroke gap or pull speed from its slider, kept on the slider's range and notches."""
        value = bounded_number(raw, *bounds)
        if value is not None:
            self.update(**{key: round(value, 2)})

    # ---- state ---------------------------------------------------------------------------------

    def update(self, **changes: Any) -> None:
        """Replace the view state (which validates it) and re-render if anything changed."""
        new = replace(self.view, **changes)
        if new != self.view:
            self.view = new
            self._render()

    def on_slider(self, spec: SliderSpec, raw: Any) -> None:
        """Update the value pill; apply the change unless a preset is moving the sliders."""
        value = bounded_number(raw, *SETTING_RANGES[spec.key], spec.step)
        if value is None:
            return
        self.slider_values[spec.key].text = f'{value}{spec.unit}'
        if not self._applying_preset:
            self.update(settings=self.view.settings.with_values(**{spec.key: value}))

    def set_trail_seconds(self, raw: Any) -> None:
        """Ghost-trail length from its slider, kept on the slider's range and notches."""
        seconds = bounded_number(raw, *TRAIL_SECONDS, TRAIL_STEP)
        if seconds is not None:
            self.update(trail_seconds=seconds)

    def set_switch(self, name: str, value: Any) -> None:
        """A view switch (split view, water pressure, water flow); only true or false from the browser count."""
        if not isinstance(value, bool):
            return
        if name == 'catch_focus' and value and not self.view.split:
            self.update(catch_focus=True, split=True, angle='hand')
        elif name == 'flow' and value and not self.view.split:
            # Water flow is best read up close: open the split view on the pulling hand.
            self.update(flow=True, split=True, angle='hand')
        else:
            self.update(**{name: value})

    def _move_sliders(self, settings: StrokeSettings) -> None:
        """Move every slider to ``settings`` without triggering one update per slider."""
        self._applying_preset = True
        try:
            for key, slider in self.sliders.items():
                slider.value = getattr(settings, key)
        finally:
            self._applying_preset = False

    def apply_preset(self, name: str) -> None:
        """Move every slider to the preset, then apply it as a single state change."""
        preset = preset_for(name, self.view.settings)
        self._move_sliders(preset)
        self.update(settings=preset)

    def apply_advice(self, tip: Advice) -> None:
        """Make one suggested change (a setting step or a cleared fault) as a single state change."""
        target = tip.apply(self.view)
        self._move_sliders(target.settings)
        self.update(settings=target.settings, faults=target.faults)

    def toggle_play(self) -> None:
        """Play or pause the animation."""
        self.update(playing=not self.view.playing)

    def toggle_fault(self, key: str) -> None:
        """Switch one stroke fault on or off."""
        self.update(faults=self.view.with_fault(key, key not in self.view.faults).faults)

    def step(self, amount: float) -> None:
        """Pause, then nudge the cycle phase by ``amount``."""
        self.update(playing=False)
        self.engine.step(amount)

    async def start(self) -> None:
        """Wait for the browser to connect, then hand the scene to the engine."""
        await ui.context.client.connected()
        self.engine.start(self.scene.id, self.scene_ids, self.view.render_params())
        # A link that carries a setup (#rate=50&faults=flathips) opens on it.
        try:
            fragment = await self.scene.client.run_javascript('location.hash', timeout=3.0)
        except TimeoutError:
            return
        linked = decode(fragment if isinstance(fragment, str) else '')
        if fragment and linked != self.view:
            self._move_sliders(linked.settings)
            self.view = linked
            self._link = encode(linked)
            self._render()

    # ---- rendering -----------------------------------------------------------------------------

    def _render(self) -> None:
        """Sync every widget and the engine with the current view state."""
        metrics = self.view.metrics()
        self._render_transport()
        self._render_presets()
        self._render_faults()
        self._render_stats(metrics)
        self._render_coach(metrics)
        self._render_drill()
        self._render_pulse(metrics)
        self._render_timeline(metrics)
        self._render_view()
        self.engine.set(self.view.render_params(metrics))
        self._sync_link()

    def _sync_link(self) -> None:
        """Keep the address bar's fragment equal to the setup, so copying the page's link shares the stroke."""
        link = encode(self.view)
        if link != self._link:
            self._link = link
            target = json.dumps('#' + link) if link else 'location.pathname + location.search'
            self.scene.client.run_javascript(f"history.replaceState(null, '', {target})")

    def _curve(self) -> SpeedCurve:
        v = self.view
        return speed_curve(v.stroke_settings(), v.faults, v.rhythm_times(), v.surge(), v.pull())

    def pin_trace(self) -> None:
        """Keep the current curve as a dotted reference, or drop the one already pinned."""
        self.trace_ref = None if self.trace_ref else self._curve()
        self._render_trace()

    def _render_trace(self) -> None:
        """Redraw the speed chart and its caption when the curve or the pinned reference changed."""
        curve = self._curve()
        key = (curve, self.trace_ref)
        if key == self._trace_key:
            return
        self._trace_key = key
        self.trace.content = trace_svg(curve, self.trace_ref)
        self.trace_pin.text = 'Clear pin' if self.trace_ref else 'Pin'
        text = f'Peak {curve.high:.2f} m/s, low {curve.low:.2f}, average {curve.mean:.2f}.'
        if self.trace_ref:
            text += f' Pinned: peak {self.trace_ref.high:.2f}, low {self.trace_ref.low:.2f}.'
        self.trace_text.text = text

    def _render_coach(self, metrics: Metrics) -> None:
        """Pace summary, then the ranked suggestions (rebuilt only when they change)."""
        self.pace['pace'].text = format_duration(metrics.seconds_per_100)
        self.pace['swolf'].text = f'{metrics.swolf:.0f}'
        self.pace['speed'].text = f'{metrics.speed:.2f} m/s'
        self.pace['effort'].text = f'{metrics.effort:.0%}'
        self._render_trace()
        tips = advice(self.view)
        layout = (tips, self.view.settings)
        if layout == self._advice_layout:
            return
        self._advice_layout = layout
        self.advice_list.clear()
        with self.advice_list:
            if not tips:
                ui.label('Nothing big left to fix at this stroke rate.').classes('lc-cue lc-cue-empty')
            for rank, tip in enumerate(tips, start=1):
                with ui.element('div').classes('lc-tip'):
                    ui.label(str(rank)).classes('lc-tip-rank')
                    with ui.element('div').classes('lc-tip-text'):
                        ui.label(tip.title).classes('lc-tip-title')
                        detail = change_text(self.view.settings, tip.settings) if tip.settings else tip.cue
                        ui.label(detail).classes('lc-tip-detail')
                        if tip.settings:
                            ui.label(tip.cue).classes('lc-tip-detail lc-tip-cue')
                    with ui.element('div').classes('lc-tip-side'):
                        saving = ui.label(f'−{tip.seconds_per_100:.1f} s').classes('lc-tip-gain')
                        saving.tooltip('Estimated time saved per 100 m')
                        apply = ui.button('Apply', on_click=lambda t=tip: self.apply_advice(t))
                        apply.props(f'flat dense no-caps aria-label="Apply: {tip.title}"').classes('lc-tip-apply')

    def _render_drill(self) -> None:
        """Explain the selected drill and name it on the stage."""
        drill = self.view.drill
        hint = DRILLS[drill].hint
        self.drill_hint.text = hint if drill == 'off' else f'{hint} Estimates stay on the full stroke.'
        self.brand.text = BRAND if drill == 'off' else f'{DRILLS[drill].label} drill'
        rhythm = self.view.rhythm
        note = ' Rhythm swing sets how uneven it is: short strokes slip more, long ones lose momentum, and pace slows.'
        if drill not in ('off', 'fist'):
            self.rhythm_hint.text = 'Rhythm follows in the Full and Fist drills; this drill keeps even strokes.'
        else:
            self.rhythm_hint.text = f'Count {RHYTHMS[rhythm].counts}. {RHYTHMS[rhythm].hint}' + (
                note
                if rhythm == 'gallop'
                else ' Rhythm swing sets how strongly it surges.'
                if rhythm == 'waltz'
                else ''
            )

    def _render_pulse(self, metrics: Metrics) -> None:
        """Slider values, enabled state and the trade-off in words."""
        v = self.view
        for key, (slider, value, unit) in self.pulse_sliders.items():
            value.text = f'{getattr(v, key):g}{unit}'
            self._enable(slider, v.pulse)
        self._enable(self.pulse_tap, v.pulse)
        if not v.pulse:
            self.pulse_hint.text = (
                'Hold a long glide, then rip one hand through on demand: fewer, faster strokes. '
                'Press Stroke (or T) to fire early; otherwise it strokes every gap.'
            )
            return
        slip = v.effective_hold()[1]
        self.pulse_hint.text = (
            f'{60 / v.pulse_gap:.0f} strokes a minute. The body keeps {metrics.momentum:.0%} of its speed into '
            f'each catch, so the {v.pulse_pull:g}× pull slips {slip:.0%}: '
            + (
                'the water is still moving and the hand holds.'
                if slip < 0.25
                else 'too little moving water, so the hand mostly spins it.'
            )
            + ' A narrow pull holds better at speed.'
        )

    def _render_view(self) -> None:
        """Show or hide the second camera; it is created on first use so a single view stays cheap."""
        v = self.view
        self.trail_value.text = f'{v.trail_seconds:.1f} s'
        self._enable(self.trail_slider, v.trail != 'off')
        layout = (v.split, v.angle)
        if layout == self._view_layout:
            return
        split_changed = self._view_layout is None or self._view_layout[0] != v.split
        self._view_layout = layout
        if v.split and self.second_view is None:
            with self.second_pane:
                self.second_view = ui.scene_view(self.scene, camera=ui.scene.perspective_camera(fov=42), fps=60)
        if v.split:
            self.views.classes(add='lc-split')
        else:
            self.views.classes(remove='lc-split')
        self._enable(self.angle_toggle, v.split)
        self.angle_label.text = f'{ANGLE_LABELS[v.angle]} view'
        if self.second_view is not None:
            self.second_view.props(f'fps={60 if v.split else 1}')
            self.engine.set_view(self.second_view.id, v.angle)
        if split_changed:
            self.engine.fit()

    _enable = staticmethod(enable)

    def _render_transport(self) -> None:
        """Swap the play button's icon and accessible label."""
        playing = self.view.playing
        self.play_button.props(f'icon={"pause" if playing else "play_arrow"}')
        self.play_button.props(f'aria-label="{"Pause" if playing else "Play"}"')

    def _render_presets(self) -> None:
        """Highlight the preset that matches the settings, or badge the stroke as Custom."""
        active = matching_preset(self.view.settings)
        self.preset_badge.text = 'Custom' if active is None else 'Preset'
        self.preset_badge.classes(replace='lc-badge lc-badge-custom' if active is None else 'lc-badge')
        for name, button in self.preset_buttons.items():
            button.props(f'aria-pressed={str(name == active).lower()}')
            if name == active:
                button.classes(add='lc-active')
            else:
                button.classes(remove='lc-active')

    def _render_faults(self) -> None:
        """Update fault chips, the count badge, and the cue list (only when faults change)."""
        active = self.view.faults
        if active == self._fault_layout:
            return
        self._fault_layout = active
        count = sum(not FAULTS[key].good for key in active)
        self.fault_badge.text = f'{count} on' if count else 'Clean'
        self.fault_badge.classes(replace='lc-badge lc-badge-fault' if count else 'lc-badge')
        self.clear_faults.set_visibility(bool(active))
        for key, button in self.fault_buttons.items():
            on = key in active
            if on:
                button.classes(add='lc-active')
            else:
                button.classes(remove='lc-active')
            button.props(f'aria-pressed={str(on).lower()}')
        self.cues.clear()
        with self.cues:
            if not active:
                hint = 'Switch on a fault, a good-form cue or paddles to see how it changes the stroke.'
                ui.label(hint).classes('lc-cue lc-cue-empty')
            for key, fault in FAULTS.items():
                if key in active:
                    with ui.element('div').classes('lc-cue'):
                        ui.label(f'{fault.label}: ').classes('lc-cue-name')
                        ui.label(fault.cue).classes('inline')

    def _render_stats(self, metrics: Metrics, context: str = '') -> None:
        """Fill in the estimate tiles and colour the hold banner."""
        self.estimate_title.text = context
        tone = 'lc-good' if metrics.holding else 'lc-bad'
        self.stats['dps'].text = f'{metrics.distance_per_stroke:.2f} m'
        self.stats['spl'].text = f'{metrics.strokes_per_25:.1f}'
        self.stats['t25'].text = format_duration(metrics.seconds_per_25)
        self.stats['carry'].text = f'{metrics.momentum:.0%}'
        self.stats['dps'].classes(replace=f'lc-stat-value {tone}')
        self.hold_banner.classes(replace=f'lc-hold {tone}')
        self.hold_icon.name = 'check_circle' if metrics.holding else 'warning'
        self.hold_text.text = 'Hand hold' if metrics.holding else 'Hand slipping'

    def _render_timeline(self, metrics: Metrics) -> None:
        """Size the phase segments: recovery moves with stroke rate, a heavy felt load slows the
        hand under water and shortens the recovery, and spinning arms squeeze the pull."""
        s = self.view.settings
        faults = self.view.faults
        feel = felt_load(metrics.hold_quality, s.drive / 100, hand_area(faults))
        bounds = timeline_boundaries(path_length(s.rate), 'rushing' in faults, s.glide, feel, 'earlyexit' in faults)
        starts = (0.0, *bounds, 1.0)
        if starts == self._segment_layout:
            return
        self._segment_layout = starts
        for segment, (start, end) in zip(self.segments, pairwise(starts), strict=True):
            segment.style(f'left:{start * 100:.2f}%; width:{(end - start) * 100:.2f}%')
            if end - start < NARROW_SEGMENT:
                segment.classes(add='lc-seg-narrow')
            else:
                segment.classes(remove='lc-seg-narrow')


@ui.page('/')
async def index() -> None:
    """Build a fresh page, with its own state, for each browser tab."""
    if hosted():
        ui.link('Sign out', '/logout').classes('self-end')
    page = LongCatchPage()
    page.build()
    await page.start()
