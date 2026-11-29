// Run with `node tools/browser_checks.js [URL]` from the repository root (default http://127.0.0.1:8080/).
// Golden arm paths: where each elbow and wrist sits (relative to the body, in metres) at twelve points of the
// stroke for three setups, against tests/golden_arms.json. A change to the arm solver that moves a joint by more
// than 2 cm shows up here. Regenerate on purpose with UPDATE_GOLDEN=1 node tools/browser_checks.js ... browser_golden
async page => {
  const url = page.context().__studioUrl || 'http://127.0.0.1:8080/';
  const goldenFile = path.join(__dirname, '..', 'tests', 'golden_arms.json');
  const view = await page.context().newPage();
  const errors = [];
  view.on('pageerror', error => errors.push(error.message));
  await view.setViewportSize({width: 1440, height: 1000});
  await view.addInitScript(() => {
    let engine;
    Object.defineProperty(window, 'LongCatch', {
      configurable: true,
      get: () => engine,
      set(value) {
        engine = value;
        const start = value.start, set = value.set;
        value.start = (...args) => { window.__start = args; return start(...args); };
        value.set = params => { window.__params = params; return set(params); };
      },
    });
  });
  try {
    await view.goto(url);
    await view.waitForFunction(() => window.__start && window.LongCatch.ready());
    const setups = [];
    for (const name of ['Long light', 'Compact connected', 'Short slipping']) {
      const before = await view.evaluate(() => window.__updates = (window.__updates || 0));
      await view.getByRole('button', {name, exact: true}).click();
      await view.waitForFunction(() => window.__params?.rate && window.__params.drill === 'off');
      await view.waitForTimeout(400);
      setups.push([name, await view.evaluate(() => window.__params)]);
    }
    await view.evaluate(() => {
      window.LongCatch.setActive(false);
      window.__engine = window.createLongCatchEngine({externalClock: true});
      window.__engine.start(...window.__start.slice(0, 2), {...window.__start[2], playing: false});
    });
    await view.waitForFunction(() => window.__engine.ready());
    const sampled = await view.evaluate(setups => {
      const [id, ids] = window.__start, scene = getElement(id), engine = window.__engine;
      const body = scene.objects.get(ids.chest).mesh.parent;
      const out = {};
      for (const [name, params] of setups) {
        engine.set({...params, speedCurve: null, playing: false, trail: 'off', pressure: false});
        engine.reset();
        const rows = [];
        for (let i = 0; i < 12; i++) {
          engine.advance(0);
          body.updateMatrixWorld(true);
          const row = [];
          for (const joint of ['elR', 'wrR', 'elL', 'wrL']) {
            const p = scene.objects.get(ids[joint]).mesh.getWorldPosition(new body.position.constructor());
            body.worldToLocal(p);
            row.push(...p.toArray().map(v => Math.round(v * 1000) / 1000));
          }
          rows.push(row);
          engine.step(1 / 12);
        }
        out[name] = rows;
      }
      return out;
    }, setups);
    if (process.env.UPDATE_GOLDEN) {
      fs.writeFileSync(goldenFile, JSON.stringify(sampled));
      return {checks: 'passed', updated: goldenFile};
    }
    const golden = JSON.parse(fs.readFileSync(goldenFile, 'utf8'));
    let worst = 0;
    for (const [name, rows] of Object.entries(sampled)) {
      rows.forEach((row, i) => row.forEach((v, k) => {
        const gap = Math.abs(v - golden[name][i][k]);
        worst = Math.max(worst, gap);
        if (gap > 0.02) throw Error(`${name}: joint value ${k} at step ${i} moved ${gap.toFixed(3)} m from the golden path`);
      }));
    }
    if (errors.length) throw Error(errors.join('; '));
    return {checks: 'passed', worstGapMetres: +worst.toFixed(4)};
  } finally {
    await view.close();
  }
}
