"""Share links: a setup round-trips through the fragment, and nothing unusable gets through."""

import pytest

from long_catch.model import PRESETS, StrokeSettings, ViewState
from long_catch.share import MAX_LENGTH, decode, encode


def test_the_defaults_make_an_empty_fragment():
    assert encode(ViewState()) == ''
    assert decode('') == ViewState()


@pytest.mark.parametrize('name', PRESETS)
def test_every_preset_round_trips(name):
    view = ViewState(settings=PRESETS[name])
    assert decode(encode(view)) == view


def test_faults_drill_and_rhythm_round_trip():
    view = ViewState(
        settings=StrokeSettings(rate=55, swing=80, surge=30),
        faults=frozenset({'flathips', 'crossover'}),
        drill='fist',
        rhythm='waltz',
    )
    link = encode(view)
    assert 'flathips' in link and 'rhythm=waltz' in link
    assert decode('#' + link) == view


def test_only_changed_values_are_written():
    assert encode(ViewState(settings=StrokeSettings(rate=50))) == 'rate=50'


@pytest.mark.parametrize(
    'fragment',
    [
        'rate=banana',
        'rate=9999',
        'rate=-5',
        'drill=moonwalk',
        'rhythm=',
        'faults=nope,alsonope',
        '=&&=',
        'x' * (MAX_LENGTH + 1),
    ],
)
def test_unusable_links_leave_the_defaults(fragment):
    assert decode(fragment) == ViewState()


def test_a_good_value_survives_a_bad_neighbour():
    view = decode('rate=50&catch=banana&faults=flathips,nope')
    assert view.settings.rate == 50 and view.settings.catch == StrokeSettings().catch
    assert view.faults == frozenset({'flathips'})


def test_tap_stroke_survives_a_link():
    from dataclasses import replace

    from long_catch.model import ViewState
    from long_catch.share import decode, encode

    view = replace(ViewState(), pulse=True, pulse_gap=2.5, pulse_pull=1.8)
    assert decode(encode(view)) == view
    assert decode('tap=1&gap=99&pull=x').pulse_gap == ViewState().pulse_gap
