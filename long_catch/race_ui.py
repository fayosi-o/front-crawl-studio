"""The Race tab: independent lane settings and a browser-owned race clock, on the same page."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from typing import Any

from nicegui import ui

from long_catch.controls import (
    RHYTHM_LABELS,
    SLIDERS,
    SliderSpec,
    bounded_number,
    enable,
    icon_button,
    section_title,
    stroke_controls,
)
from long_catch.engine import RaceEngine
from long_catch.model import (
    FAULTS,
    PRESETS,
    RACE_DISTANCES,
    RACE_PLAYBACK_SPEEDS,
    RHYTHMS,
    SETTING_RANGES,
    Metrics,
    RaceConfig,
    ViewState,
    format_duration,
    matching_preset,
    preset_for,
)
from long_catch.swimmer import SwimmerBuilder
from long_catch.theme import PALETTE


class RaceMode:
    """Independent lane settings and a browser-owned race clock, on the same page."""

    def __init__(self, studio_view: Callable[[], ViewState], show_estimates: Callable[[Metrics, str], None]) -> None:
        self.studio_view = studio_view
        self.show_estimates = show_estimates
        self.engine = RaceEngine()
        self.swimmers = [ViewState(settings=PRESETS[name]) for name in ('Long power', 'Short slipping')]
        self.distance = 50
        self.count = 2
        self.selected = 0
        self.applying = False
        self.scenes: list[dict[str, Any]] = []
        self.scene_elements: list[ui.scene] = []
        self.names: list[ui.label] = []
        self.estimates: list[ui.label] = []
        self.sliders: dict[str, ui.slider] = {}
        self.values: dict[str, ui.label] = {}
        self._last_config: RaceConfig | None = None

    def config(self) -> RaceConfig:
        return RaceConfig(tuple(self.swimmers[: self.count]), self.distance)

    def build(self) -> None:
        with ui.element('div').classes('lc-race-stage'):
            with ui.element('div').classes('lc-race-heading'):
                with ui.column().classes('gap-0'):
                    ui.label('Race lab').classes('lc-title')
                    ui.label('Estimated race / continuous swim').classes('lc-subtitle')
                with ui.column().classes('items-end gap-0'):
                    ui.label('Ready').classes('lc-race-status')
                    ui.label('0.00 s').classes('lc-race-clock')
            with ui.element('div').classes('lc-race-lanes') as self.lanes:
                for i, key in enumerate(('a', 'b')):
                    with ui.element('div').classes(f'lc-race-lane lc-race-lane-{key}') as lane:
                        if i == 1:
                            self.second_lane = lane
                        with ui.element('div').classes('lc-race-lane-title'):
                            ui.label(key.upper()).classes(f'lc-lane-tag lc-lane-{key}').props(
                                f'aria-label="Swimmer {key.upper()}"'
                            )
                            self.names.append(ui.label().classes('lc-race-setup-name'))
                            self.estimates.append(ui.label().classes('lc-race-est'))
                            ui.label().classes(f'lc-race-gap lc-race-gap-{key}')
                        # race.js flashes each split here as the swimmer touches a wall
                        ui.label().classes(f'lc-race-toast lc-race-toast-{key}').props('hidden aria-live=polite')
                        scene = ui.scene(
                            width=600,
                            height=550,
                            grid=False,
                            background_color=PALETTE.background,
                            fps=60,
                            camera=ui.scene.perspective_camera(fov=42),
                        )
                        with scene:
                            palette = replace(PALETTE, cap=PALETTE.hold if i == 0 else PALETTE.patch)
                            ids = SwimmerBuilder(palette=palette).build()
                        scene.move_camera(0.3, -2.5, 1.8, -0.3, 0, -0.15, duration=0)
                        self.scenes.append({'id': scene.id, 'ids': ids})
                        self.scene_elements.append(scene)
            self._build_board()
        self._build_panel()
        self._render()

    def _build_board(self) -> None:
        with ui.element('div').classes('lc-race-board'):
            ui.label().classes('lc-race-summary').props('aria-live=polite')
            for i, key in enumerate(('a', 'b')):
                with ui.element('div').classes('lc-race-result') as row:
                    if i == 1:
                        self.second_result = row
                    ui.label(key.upper()).classes(f'lc-lane-tag lc-lane-{key}')
                    with (
                        ui.element('div')
                        .classes(f'lc-race-track lc-race-track-{key}')
                        .props(f'role=progressbar aria-label="Swimmer {key.upper()} distance" aria-valuemin=0')
                    ):
                        pass  # race.js draws the pool lane (ticks, turn marks, swimmer dot) into this element
                    ui.label().classes(f'lc-race-metres lc-race-metres-{key}')
                    ui.label().classes(f'lc-race-time lc-race-time-{key}')
                    ui.label().classes(f'lc-race-place lc-race-place-{key}')
            ui.element('div').classes('lc-race-axis')
            with ui.row().classes('lc-race-transport'):
                with (
                    ui.button(on_click=lambda: self.engine.call('toggle'))
                    .props('no-caps unelevated')
                    .classes('lc-race-play')
                ):
                    ui.label('Start race').classes('lc-race-play-label')
                ui.button('Reset race', icon='restart_alt', on_click=lambda: self.engine.call('reset')).props(
                    'flat no-caps'
                )
                ui.element('div').classes('lc-spacer')
                ui.toggle(
                    {speed: f'{speed:g}x' for speed in RACE_PLAYBACK_SPEEDS},
                    value=1.0,
                    on_change=lambda e: self.set_speed(e.value),
                ).props('no-caps').tooltip('Race playback speed; finish times stay in simulated seconds')
                icon_button('center_focus_strong', 'Reset race cameras', lambda: self.engine.call('resetCamera'))
            ui.element('div').classes('lc-race-finish').props('hidden')
            ui.element('div').classes('lc-race-splits')

    def _build_panel(self) -> None:
        with ui.element('div').classes('lc-panel'):
            with ui.element('div').classes('lc-card'):
                section_title('Race setup')
                ui.toggle(
                    {d: f'{d} m' for d in RACE_DISTANCES},
                    value=self.distance,
                    on_change=lambda e: self.change_distance(e.value),
                ).props('no-caps spread').classes('lc-segmented').tooltip('Race distance')
                ui.toggle(
                    {1: 'Solo', 2: 'Two swimmers'},
                    value=self.count,
                    on_change=lambda e: self.change_count(e.value),
                ).props('no-caps spread').classes('lc-segmented q-mt-sm')
                ui.label('Changing a setup resets the race. Leaving this tab pauses it.').classes('lc-race-help')
            with ui.element('div').classes('lc-card'):
                self.editor_title = section_title('Configure swimmer A')
                self.lane_toggle = (
                    ui.toggle({0: 'Swimmer A', 1: 'Swimmer B'}, value=0, on_change=lambda e: self.select_lane(e.value))
                    .props('no-caps spread')
                    .classes('lc-segmented')
                )
                self.preset = (
                    ui.select(
                        list(PRESETS),
                        label='Race preset',
                        value='Long power',
                        on_change=lambda e: self.preset_changed(e.value),
                    )
                    .props('outlined dense options-dense')
                    .classes('w-full q-mt-md')
                )
                ui.label('Race rhythm').classes('lc-form-title')
                self.rhythm_toggle = ui.toggle(
                    RHYTHM_LABELS, value='even', on_change=lambda e: self.rhythm_changed(e.value)
                ).classes('lc-segmented')
                self.rhythm_toggle.props('no-caps spread unelevated').tooltip(
                    "The selected swimmer's stroke rhythm; Rhythm swing sets how strong it is"
                )
                with ui.row().classes('lc-race-copy'):
                    ui.button('Use studio setup', on_click=self.copy_studio).props('flat dense no-caps').tooltip(
                        'Replace the selected swimmer with the studio stroke and faults'
                    )
                    self.copy_button = ui.button('Copy A to B', on_click=self.copy_lane).props('flat dense no-caps')
                    self.copy_button.tooltip('Copy the selected swimmer to the other lane')
                self.sliders, self.values = stroke_controls(
                    self.swimmers[0].settings, self.slider_changed, prefix='Race '
                )
                self.fault_select = (
                    ui.select(
                        {key: fault.label for key, fault in FAULTS.items()},
                        multiple=True,
                        value=[],
                        label='Race stroke faults',
                        on_change=lambda e: self.faults_changed(e.value),
                    )
                    .props('outlined dense use-chips options-dense')
                    .classes('w-full q-mt-md')
                )

    def start(self) -> None:
        self.engine.start(self.scenes, self.config().render_params())

    def set_active(self, active: bool) -> None:
        for i, scene in enumerate(self.scene_elements):
            scene.props(f'fps={60 if active and i < self.count else 1}')
        self.engine.call('setActive', active)

    def set_speed(self, value: Any) -> None:
        if value in RACE_PLAYBACK_SPEEDS:
            self.engine.call('setSpeed', value)

    def change_distance(self, value: Any) -> None:
        if value not in RACE_DISTANCES:
            return
        self.distance = value
        self._render()

    def change_count(self, value: Any) -> None:
        if value not in (1, 2):
            return
        self.count = value
        if value == 1:
            self.selected = 0
        self.second_lane.set_visibility(value == 2)
        self.second_result.set_visibility(value == 2)
        self.scene_elements[1].props(f'fps={60 if value == 2 else 1}')
        self.lanes.classes(add='lc-race-solo' if value == 1 else '', remove='lc-race-solo' if value == 2 else '')
        enable(self.lane_toggle, value == 2)
        enable(self.copy_button, value == 2)
        self._render()

    def select_lane(self, value: Any) -> None:
        if not self.applying and value in (0, 1):
            self.selected = value
            self._render_editor()

    def preset_changed(self, name: str | None) -> None:
        if not self.applying and name is not None:
            view = self.swimmers[self.selected]
            self.swimmers[self.selected] = replace(view, settings=preset_for(name, view.settings))
            self._render()

    def slider_changed(self, spec: SliderSpec, raw: Any) -> None:
        value = bounded_number(raw, *SETTING_RANGES[spec.key], spec.step)
        if not self.applying and value is not None:
            view = self.swimmers[self.selected]
            self.swimmers[self.selected] = replace(view, settings=view.settings.with_values(**{spec.key: value}))
            self._render()

    def faults_changed(self, values: list[str]) -> None:
        if not self.applying:
            self.swimmers[self.selected] = replace(self.swimmers[self.selected], faults=frozenset(values))
            self._render()

    def rhythm_changed(self, value: Any) -> None:
        if not self.applying and value in RHYTHMS:
            self.swimmers[self.selected] = replace(self.swimmers[self.selected], rhythm=value)
            self._render()

    def copy_studio(self) -> None:
        source = self.studio_view()
        self.swimmers[self.selected] = replace(
            self.swimmers[self.selected], settings=source.settings, faults=source.faults, rhythm=source.rhythm
        )
        self._render()

    def copy_lane(self) -> None:
        self.swimmers[1 - self.selected] = replace(self.swimmers[self.selected])
        self._render()

    def _render_editor(self) -> None:
        view = self.swimmers[self.selected]
        self.applying = True
        try:
            self.lane_toggle.value = self.selected
            self.preset.value = matching_preset(view.settings)
            self.fault_select.value = sorted(view.faults)
            self.rhythm_toggle.value = view.rhythm
            for spec in SLIDERS:
                value = getattr(view.settings, spec.key)
                self.sliders[spec.key].value = value
                self.values[spec.key].text = f'{value}{spec.unit}'
        finally:
            self.applying = False
        self.editor_title.text = f'Configure swimmer {"B" if self.selected else "A"}'
        self.editor_title.classes(replace=f'lc-section-title lc-lane-{"b" if self.selected else "a"}')
        self.preset.props(f'display-value="{matching_preset(view.settings) or "Custom"}"')
        self.copy_button.text = 'Copy B to A' if self.selected else 'Copy A to B'
        self.show_estimates(view.metrics(), f'Swimmer {"B" if self.selected else "A"} estimates')

    def _render(self) -> None:
        finishes = RaceConfig(tuple(self.swimmers), self.distance).finish_times()  # both lanes, even in solo
        for i, view in enumerate(self.swimmers):
            self.names[i].text = matching_preset(view.settings) or 'Custom'
            metrics = view.metrics()
            finish = finishes[i]
            speed = 25 / metrics.seconds_per_25
            self.estimates[i].text = format_duration(finish)
            self.estimates[i].props(
                f'title="{speed:.2f} m/s, {metrics.distance_per_stroke:.2f} m per stroke, estimated finish"'
            )
        self._render_editor()
        config = self.config()
        if config != self._last_config:
            self._last_config = config
            self.engine.set(config.render_params())
