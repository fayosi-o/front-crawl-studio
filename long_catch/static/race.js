// One race clock drives independent instances of the studio's swimmer engine.
window.LongCatchRace = (() => {
  const R = {dots: [], engines: [], config: null, elapsed: 0, speed: 1, running: false, active: false, last: null, ready: false};
  const nodes = {};
  const node = selector => nodes[selector] || (nodes[selector] = document.querySelector(`.lc-race ${selector}`));
  const text = (selector, value) => {
    const el = node(selector);
    if (el && el.textContent !== value) el.textContent = value;
  };
  const duration = seconds => {
    const centiseconds = Math.round(seconds * 100), minutes = Math.floor(centiseconds / 6000);
    const rest = ((centiseconds % 6000) / 100).toFixed(2);
    return minutes ? `${minutes}:${rest.padStart(5, '0')}` : `${rest} s`;
  };
  const POOL = 25, NS = 'http://www.w3.org/2000/svg';
  const svgEl = (tag, attrs, parent) => {
    const el = document.createElementNS(NS, tag);
    Object.entries(attrs).forEach(([k, v]) => el.setAttribute(k, v));
    if (parent) parent.appendChild(el);
    return el;
  };
  const htmlEl = (tag, cls, content, parent) => {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (content !== undefined) el.textContent = content;
    if (parent) parent.appendChild(el);
    return el;
  };
  const LANE_KEYS = ['a', 'b'];
  const shown = {splits: '', finish: ''};

  // Pool strip: wall to wall, a tick every 5 m, a turn mark at each wall, a dot per swimmer (moved by drawHud).
  function buildPool() {
    const total = R.config.distance;
    R.dots = [];
    LANE_KEYS.forEach((key, i) => {
      const track = node(`.lc-race-track-${key}`);
      if (!track) return;
      node(`.lc-race-track-${key}`).replaceChildren();
      const svg = svgEl('svg', {width: '100%', height: 26, 'aria-hidden': 'true', class: 'lc-pool'}, track);
      svgEl('rect', {x: 0, y: 5, width: '100%', height: 16, rx: 3, class: 'lc-pool-water'}, svg);
      for (let m = 0; m <= total; m += 5) {
        const wall = m % POOL === 0, x = `${100 * m / total}%`;
        svgEl('line', {x1: x, x2: x, y1: wall ? 3 : 5, y2: wall ? 23 : 9, class: wall ? 'lc-pool-wall' : 'lc-pool-tick'}, svg);
      }
      R.dots[i] = svgEl('circle', {cx: '0%', cy: 13, r: 6, class: `lc-pool-dot lc-pool-dot-${key}`}, svg);
    });
    const axis = node('.lc-race-axis');
    if (axis) {
      axis.replaceChildren();
      const svg = svgEl('svg', {width: '100%', height: 14, 'aria-hidden': 'true'}, axis);
      for (let m = 0; m <= total; m += POOL) {
        const t = svgEl('text', {x: `${100 * m / total}%`, y: 11, 'text-anchor': m === 0 ? 'start' : m === total ? 'end' : 'middle'}, svg);
        t.textContent = `${m} m`;
      }
    }
    shown.splits = shown.finish = '';
  }

  // Splits: one row per length, a column per swimmer and the gap; the faster time is highlighted once both are in.
  function drawSplits(lanes) {
    const box = node('.lc-race-splits');
    if (!box) return;
    const passed = lanes.map(lane => lane.profile.splits.filter(t => t <= R.elapsed + 1e-9).length);
    const key = `${R.config.distance}|${lanes.length}|${passed.join(',')}`;
    if (key === shown.splits) return;
    shown.splits = key;
    box.replaceChildren();
    if (!passed.some(Boolean)) return;
    const table = htmlEl('table', 'lc-splits-table', undefined, box);
    const head = htmlEl('tr', '', undefined, htmlEl('thead', '', undefined, table));
    ['Length', ...(lanes.length === 2 ? ['A', 'B', 'Gap'] : ['A'])].forEach(h => htmlEl('th', '', h, head));
    const body = htmlEl('tbody', '', undefined, table);
    const lengths = lanes[0].profile.splits.length;
    for (let n = 0; n < lengths; n++) {
      const times = lanes.map(lane => (lane.profile.splits[n] <= R.elapsed + 1e-9 ? lane.profile.splits[n] : null));
      if (times.every(t => t === null)) break;
      const row = htmlEl('tr', '', undefined, body);
      htmlEl('td', '', `${Math.min(R.config.distance, (n + 1) * POOL)} m`, row);
      const faster = times.length === 2 && times[0] !== null && times[1] !== null ? (times[0] < times[1] ? 0 : times[1] < times[0] ? 1 : -1) : -1;
      times.forEach((t, i) => htmlEl('td', `${i ? 'lc-split-b' : 'lc-split-a'}${faster === i ? ' lc-split-best' : ''}`, t === null ? '' : t.toFixed(2), row));
      if (times.length === 2) {
        const gap = times[0] !== null && times[1] !== null ? times[1] - times[0] : null;
        htmlEl('td', 'lc-split-gap', gap === null ? '' : Math.abs(gap) < 0.005 ? 'level' : `${gap > 0 ? 'A' : 'B'} +${Math.abs(gap).toFixed(2)}`, row);
      }
    }
  }

  // Finish banner: winner, margin and where each swimmer's time went (lane.breakdown, when the model sends it).
  function drawFinish(lanes, done) {
    const box = node('.lc-race-finish');
    if (!box) return;
    const key = done ? `${R.config.distance}|${lanes.map(l => l.finishTime).join(',')}` : '';
    if (key === shown.finish) return;
    shown.finish = key;
    box.replaceChildren();
    box.hidden = !done;
    if (!done) return;
    const [a, b] = lanes.map(lane => lane.finishTime);
    const headline = lanes.length === 1 ? `Swimmer A: ${duration(a)}`
      : Math.abs(a - b) < 0.005 ? 'Dead heat' : `Swimmer ${a < b ? 'A' : 'B'} wins by ${duration(Math.abs(a - b))}`;
    htmlEl('div', 'lc-finish-title', headline, box);
    lanes.forEach((lane, i) => {
      const parts = [`${duration(lane.finishTime)}`];
      const bd = lane.breakdown;
      if (bd) {
        const gain = (label, s) => `${label} ${Math.abs(s).toFixed(1)} s ${s <= 0 ? 'gained' : 'lost'}`;
        parts.push(gain('start', bd.start), gain('turns', bd.turns), gain('fatigue', bd.fatigue));
      }
      const row = htmlEl('div', 'lc-finish-row', undefined, box);
      htmlEl('span', `lc-lane-tag lc-lane-${LANE_KEYS[i]}`, LANE_KEYS[i].toUpperCase(), row);
      htmlEl('span', '', parts.join(' · '), row);
    });
  }
  const endTime = () => Math.max(...R.config.lanes.map(lane => lane.finishTime));
  const finished = () => R.elapsed >= endTime();

  // Distance swum by ``seconds``: the model's race profile (dive, strokes, wall pushes, fatigue), sampled every step.
  function distanceAt(lane, seconds) {
    const {step, metres} = lane.profile, i = Math.min(metres.length - 1, Math.max(0, seconds / step)), lo = Math.floor(i);
    const hi = Math.min(lo + 1, metres.length - 1);
    return metres[lo] + (metres[hi] - metres[lo]) * (i - lo);
  }

  // Tell each lane's engine whether the swimmer is streamlined (under water off the block or a wall) and how much
  // of their stroke pace is left after fatigue; the engine holds the arms out in front and sets the speed.
  function pose(lane, i, seconds) {
    const {step, streamline, pace} = lane.profile, k = Math.min(streamline.length - 1, Math.max(0, Math.round(seconds / step)));
    R.engines[i].setRace(streamline[k], pace[k]);
  }

  function drawHud() {
    const lanes = R.config.lanes, done = finished();
    const status = !R.ready ? 'Loading lanes' : done ? 'Finished' : R.running ? 'Racing' : R.elapsed ? 'Paused' : 'Ready';
    const root = node('.lc-race-board');
    if (!root) return;
    root.dataset.status = status;
    root.dataset.elapsed = R.elapsed;
    text('.lc-race-status', status);
    text('.lc-race-clock', duration(R.elapsed));
    text('.lc-race-play-label', done ? 'Race again' : R.running ? 'Pause race' : R.elapsed ? 'Resume race' : 'Start race');
    node('.lc-race-play').disabled = !R.ready;
    const best = Math.min(...lanes.map(lane => lane.finishTime));
    lanes.forEach((lane, i) => {
      const key = i ? 'b' : 'a', time = Math.min(R.elapsed, lane.finishTime);
      const arrived = R.elapsed >= lane.finishTime;
      const metres = arrived ? R.config.distance : distanceAt(lane, time);
      const percent = 100 * metres / R.config.distance;
      const track = node(`.lc-race-track-${key}`);
      track.setAttribute('aria-valuenow', metres.toFixed(2));
      track.setAttribute('aria-valuemax', R.config.distance);
      if (R.dots[i]) R.dots[i].setAttribute('cx', `${percent}%`);
      text(`.lc-race-metres-${key}`, `${metres.toFixed(1)} / ${R.config.distance} m`);
      text(`.lc-race-time-${key}`, duration(time));
      const tied = lanes.length === 2 && Math.abs(lanes[0].finishTime - lanes[1].finishTime) < 0.005;
      const result = arrived ? (lanes.length === 1 ? '' : tied ? 'Tie' : lane.finishTime === best ? '1st' : '2nd') : '';
      text(`.lc-race-place-${key}`, result);
    });
    drawSplits(lanes);
    drawFinish(lanes, done);
    let summary = lanes.length === 2 ? 'Same start, independent strokes.' : '';
    if (done) summary = '';
    else if (R.elapsed > 0 && lanes.length === 2) {
      const positions = lanes.map(lane => distanceAt(lane, R.elapsed));
      const gap = Math.abs(positions[0] - positions[1]);
      summary = gap < 0.05 ? 'Level'
        : `${positions[0] > positions[1] ? 'A' : 'B'} leads by ${gap.toFixed(1)} m`;
    }
    text('.lc-race-summary', summary);
  }

  function reset() {
    R.elapsed = 0; R.running = false; R.last = null;
    R.engines.forEach(engine => { engine.setRace(0, 1); engine.reset(); });
    drawHud();
  }

  function frame(t) {
    requestAnimationFrame(frame);
    if (!R.active || document.hidden || !R.config) { R.last = null; return; }
    if (!R.ready) {
      R.ready = R.engines.slice(0, R.config.lanes.length).every(engine => engine.ready());
      if (!R.ready) { R.last = null; return; }
      R.engines.forEach(engine => engine.reset());
    }
    const dt = R.last === null ? 0 : Math.min(0.1, (t - R.last) / 1000);
    R.last = t;
    if (R.running) {
      const next = Math.min(endTime(), R.elapsed + dt * R.speed);
      R.config.lanes.forEach((lane, i) => {
        pose(lane, i, Math.min(R.elapsed, lane.finishTime));
        R.engines[i].advance(Math.min(next, lane.finishTime) - Math.min(R.elapsed, lane.finishTime));
      });
      R.elapsed = next;
      if (finished()) R.running = false;
    }
    drawHud();
  }

  function set(config) {
    R.config = config; R.ready = false;
    config.lanes.forEach((lane, i) => R.engines[i].set(lane.params));
    buildPool();
    reset();
    R.engines.forEach(engine => engine.fit());
  }

  function toggle() {
    if (!R.ready || !R.active) return;
    if (finished()) reset();
    R.running = !R.running;
    R.last = null;
    drawHud();
  }

  return {
    start(scenes, config) {
      if (R.engines.length) return;
      R.engines = scenes.map((scene, i) => {
        const engine = window.createLongCatchEngine({root: `.lc-race-lane-${i ? 'b' : 'a'}`, externalClock: true});
        engine.start(scene.id, scene.ids, config.lanes[i]?.params || config.lanes[0].params);
        return engine;
      });
      set(config);
      R.active = true;
      requestAnimationFrame(frame);
      document.addEventListener('keydown', e => {
        if (!R.active || e.code !== 'Space' || e.ctrlKey || e.metaKey || e.altKey || e.repeat) return;
        if (document.activeElement?.closest('input, textarea, button, [role="slider"], [role="tab"], [role="combobox"], [contenteditable]')) return;
        e.preventDefault();
        node('.lc-race-play').click();
      });
    },
    set, toggle, reset,
    setSpeed(speed) { R.speed = speed; R.last = null; },
    setActive(active) {
      R.active = active; R.running = false; R.last = null;
      if (active) R.engines.forEach(engine => engine.fit());
      if (R.config) drawHud();
    },
    resetCamera() { R.engines.forEach(engine => engine.resetCamera()); },
  };
})();
