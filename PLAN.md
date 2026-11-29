# Race, split view and phone view

Contract between tasks: each lane in `RaceConfig.render_params()['lanes'][i]` gains
`breakdown: {start, turns, fatigue}` (seconds lost vs steady swimming at the estimate speed; negative = gained)
and `lengthPace: [m/s per length]`. The UI must cope if they are missing.

## Wave 1 (parallel, disjoint files)
- [x] **T1 Model** (M1, M2). Files: `long_catch/physics.py`, `long_catch/model.py`, `tests/test_physics.py`, `tests/test_model.py`.
  Accept: breakdown + lengthPace in lane params; start+turns+fatigue ~= finish - steady time; one pace per length; tests pass.
- [x] **T2 Race view** (V1, V2, V3). Files: `long_catch/static/race.js`, `long_catch/race_ui.py`, race rules in `long_catch/static/app.css` (`.lc-race*` only).
  Accept: lane chips replace cards; SVG pool strip with a dot per swimmer and live gap; splits table (A, B, gap);
  finish banner with winner, margin and breakdown; existing browser checks still pass.
- [x] **T3 Split view** (V4). Files: `long_catch/app.py`, `long_catch/static/engine.js` (second-camera / fit code only), split rules in `app.css` (`.lc-views`, `.lc-view*`, `.lc-brand`).
  Accept: orbit pane re-framed on split open and resize; no empty pill; arm card stays in the left pane; panes stack top/bottom on portrait.

## Wave 2
- [x] **T4 Phone pass** (V5). Hide the studio estimate strip on the Race tab, fit the race stage to the screen, transport reachable. Files: app.css phone media rules, `app.py` header only.

- [x] Review done: fixed first-turn time counted as start.

## Finish
Reviewer once on PLAN.md + diff, fix flagged items, run `/tmp/runchecks.sh`, push to `main`.
