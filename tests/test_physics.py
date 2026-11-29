"""The speed curve: an average that matches the estimate, and dips and peaks that follow the setup."""

import pytest

from long_catch.model import PRESETS, StrokeSettings, ViewState, preset_for
from long_catch.physics import SAMPLES, speed_curve


def curve(view: ViewState):
    return speed_curve(view.settings, view.faults, view.rhythm_times(), view.surge())


@pytest.mark.parametrize('name', PRESETS)
@pytest.mark.parametrize('rhythm', ['even', 'gallop', 'waltz'])
def test_the_average_speed_is_the_estimated_speed(name, rhythm):
    view = ViewState(settings=preset_for(name, StrokeSettings()), rhythm=rhythm)
    assert curve(view).mean == pytest.approx(view.metrics().speed, rel=0.01)


def test_one_group_of_strokes_gets_a_run_of_samples_per_stroke():
    even, gallop = curve(ViewState()), curve(ViewState(rhythm='gallop'))
    assert (even.strokes, len(even.v)) == (1, SAMPLES)
    assert (gallop.strokes, len(gallop.v)) == (2, 2 * SAMPLES)
    assert even.x[0] == 0.0 and even.x[-1] < 1.0


def test_a_slower_stroke_rate_coasts_further_and_swings_more():
    swings = [curve(ViewState(settings=StrokeSettings(rate=rate))).swing for rate in (30, 42, 60, 72)]
    assert swings == sorted(swings, reverse=True)


def test_a_draggy_body_slows_more_in_the_coast():
    clean = curve(ViewState())
    dragged = curve(ViewState(faults=frozenset({'flathips', 'headlift'})))
    assert dragged.low / dragged.mean < clean.low / clean.mean


def test_a_later_waltz_surge_puts_more_of_the_speed_late_in_the_stroke():
    def late_share(at):
        view = ViewState(settings=StrokeSettings(swing=100, surge=at), rhythm='waltz')
        c = curve(view)
        late = [v for x, v in zip(c.x, c.v, strict=True) if x >= 0.75]
        return (sum(late) / len(late)) / c.mean

    assert late_share(100) > late_share(0)


def test_every_speed_is_positive_and_below_a_sprinters_pace():
    for rhythm in ('even', 'gallop', 'waltz'):
        c = curve(ViewState(settings=StrokeSettings(rate=72, kick=100, beats=6), rhythm=rhythm))
        assert 0.0 < c.low and c.high < 3.0
