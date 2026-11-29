// Run with `node tools/browser_checks.js [URL]` from the repository root (default http://127.0.0.1:8080/).
// The swimmer's speed through the stroke follows the model's curve: its average matches the estimated
// speed in the Fix first card for the even, gallop and waltz rhythms, and the chart's marker sweeps across.
async page => {
  const url = page.context().__studioUrl || 'http://127.0.0.1:8080/';
  const view = await page.context().newPage();
  const errors = [];
  view.on('pageerror', error => errors.push(error.message));
  const assert = (ok, message) => { if (!ok) throw Error(message); };
  const results = {};
  try {
    await view.setViewportSize({width: 1440, height: 900});
    await view.goto(url);
    await view.waitForFunction(() => window.LongCatch?.ready() && window.LongCatch.bodySpeed);
    for (const rhythm of ['Even', 'Gallop', 'Waltz']) {
      await view.getByRole('button', {name: rhythm, exact: true}).click();
      await view.waitForTimeout(1500);
      const estimate = parseFloat(await view.locator('.lc-pace-item').nth(2).locator('.lc-pace-value').textContent());
      const sample = await view.evaluate(async () => {
        const lc = window.LongCatch, speeds = [], marks = new Set();
        // Exactly four strokes (whole groups of one or two), so the average is not biased by a part-cycle.
        const first = lc.strokeAt();
        while (lc.strokeAt() - first < 4) {
          speeds.push(lc.bodySpeed());
          marks.add(Math.round(parseFloat(document.querySelector('.lc-trace-marker')?.getAttribute('x1') || '0') / 30));
          await new Promise(r => setTimeout(r, 40));
        }
        return {mean: speeds.reduce((a, b) => a + b, 0) / speeds.length, low: Math.min(...speeds), high: Math.max(...speeds),
          marks: marks.size};
      });
      assert(Math.abs(sample.mean / estimate - 1) < 0.05, `${rhythm}: mean speed ${sample.mean.toFixed(3)} vs estimate ${estimate}`);
      assert(sample.high / sample.low > 1.15, `${rhythm}: no speed variation through the stroke`);
      assert(sample.marks >= 4, `${rhythm}: the chart marker did not sweep`);
      results[rhythm] = {estimate, mean: +sample.mean.toFixed(3), low: +sample.low.toFixed(2), high: +sample.high.toFixed(2)};
    }
    assert(await view.locator('.lc-trace svg').count() === 1, 'The speed chart is missing');
    await view.getByRole('button', {name: 'Pin', exact: true}).click();
    await view.waitForFunction(() => document.querySelector('.lc-trace .ref'));
    assert(errors.length === 0, errors.join('; '));
    return {checks: 'passed', results};
  } finally {
    await view.close();
  }
}
