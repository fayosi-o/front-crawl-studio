// Run with `node tools/browser_checks.js [URL]` from the repository root (default http://127.0.0.1:8080/).
// A link fragment opens the studio on that setup, and changing the stroke keeps the address bar's fragment current.
async page => {
  const url = (page.context().__studioUrl || 'http://127.0.0.1:8080/').replace(/#.*$/, '');
  const view = await page.context().newPage();
  const errors = [];
  view.on('pageerror', error => errors.push(error.message));
  const assert = (ok, message) => { if (!ok) throw Error(message); };
  try {
    await view.setViewportSize({width: 1440, height: 900});
    await view.goto(`${url}#rate=60&faults=flathips&rhythm=waltz&nonsense=1&catch=banana`);
    await view.waitForFunction(() => window.LongCatch?.ready());
    await view.waitForFunction(() => document.querySelector('.lc-fault-flathips')?.getAttribute('aria-pressed') === 'true');
    const rate = await view.getByRole('slider', {name: 'Stroke rate', exact: true}).getAttribute('aria-valuenow');
    assert(rate === '60', `The link's stroke rate did not apply (${rate})`);
    assert(await view.locator('.lc-pace-item').first().isVisible(), 'The page did not render');
    // Changing the stroke rewrites the fragment; a clean setup leaves none.
    const slip = view.getByRole('slider', {name: 'Slip', exact: true});
    await slip.focus();
    await slip.press('End');
    await view.waitForFunction(() => location.hash.includes('slip=100'));
    const hash = await view.evaluate(() => location.hash);
    assert(hash.includes('rate=60') && hash.includes('faults=flathips') && hash.includes('rhythm=waltz'),
      `The fragment lost part of the setup: ${hash}`);
    assert(errors.length === 0, errors.join('; '));
    return {checks: 'passed', hash};
  } finally {
    await view.close();
  }
}
