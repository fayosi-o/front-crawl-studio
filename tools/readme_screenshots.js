// Regenerate the README screenshots in docs/screenshots from a running Long Catch server.
//
// Usage: node tools/readme_screenshots.js [URL] [name ...]   (default http://127.0.0.1:8080/, every shot)
// Each shot opens a fresh page, sets up the stroke and view, pauses at a fixed phase and saves the PNG.
const path = require('path');
const { launchChromium } = require('./playwright_env');

const args = process.argv.slice(2);
const url = args[0] && /^https?:/.test(args[0]) ? args.shift() : 'http://127.0.0.1:8080/';
const OUT = path.join(__dirname, '..', 'docs', 'screenshots');

const button = (page, name) => page.getByRole('button', { name, exact: true }).first().click();
const toggle = (page, name) => page.getByRole('switch', { name }).first().click()
  .catch(() => page.getByText(name, { exact: true }).first().click());
async function pauseAt(page, phase) {
  await page.getByRole('button', { name: 'Pause' }).first().click().catch(() => {});
  await page.waitForTimeout(300);
  await page.evaluate(ph => { const L = window.LongCatch; L.step(ph - L.step(0)); L.advance(0); }, phase);
  await page.waitForTimeout(400);
}
const reveal = (page, text) => page.getByText(text, { exact: true }).first().scrollIntoViewIfNeeded();
// The 3D view on its own, without the panel: the box round every visible scene canvas (two in the split view).
const sceneOnly = page => page.evaluate(() => {
  const boxes = [...document.querySelectorAll('canvas')].map(c => c.getBoundingClientRect()).filter(r => r.width > 50 && r.height > 50);
  const x = Math.min(...boxes.map(r => r.left)), y = Math.min(...boxes.map(r => r.top));
  return { x, y, width: Math.round(Math.max(...boxes.map(r => r.right)) - x), height: Math.round(Math.max(...boxes.map(r => r.bottom)) - y) };
});

const SHOTS = {
  async hero(page) {
    await button(page, 'Hands');
    await pauseAt(page, 0.4);
  },
  async 'stroke-faults'(page) {
    await button(page, 'Short slipping');
    for (const f of ['Crossover', 'Sinking legs', 'Snaking']) await button(page, f);
    await reveal(page, 'Crossover');
    await pauseAt(page, 0.18);
  },
  async 'split-view'(page) {
    await toggle(page, 'Split view');
    await button(page, 'Below');
    await button(page, 'Both');
    await pauseAt(page, 0.35);
    return sceneOnly(page);
  },
  async 'high-elbow-catch'(page) {
    await toggle(page, 'Split view');
    await button(page, 'Hand');
    await button(page, 'Hands');
    await pauseAt(page, 0.22);
    return sceneOnly(page);
  },
  async 'catch-up-fix-first'(page) {
    await button(page, 'Catch-up');
    await button(page, 'Hands');
    await reveal(page, 'Apply: Hold the water').catch(() => {});
    await page.getByRole('button', { name: 'Apply: Hold the water' }).first().scrollIntoViewIfNeeded();
    await pauseAt(page, 0.1);
  },
  async 'push-inspection'(page) {
    await pauseAt(page, 0.58);
  },
  async 'below-catch'(page) {
    await toggle(page, 'Split view');
    await button(page, 'Below');
    await button(page, 'Hands');
    await page.getByRole('button', { name: 'Below', exact: true }).first().scrollIntoViewIfNeeded();
    await pauseAt(page, 0.14);
  },
  async 'race-comparison'(page) {
    await page.getByText('Race', { exact: true }).first().click();
    await page.waitForTimeout(2500);
    await page.getByText('Start race', { exact: true }).first().click();
    await page.waitForTimeout(7000);
    await page.getByText('Pause race', { exact: true }).first().click();
    await page.waitForTimeout(500);
  },
};
const SIZES = {
  hero: [1152, 720], 'stroke-faults': [1152, 720], 'split-view': [1152, 720], 'high-elbow-catch': [1152, 720],
  'catch-up-fix-first': [800, 600], 'push-inspection': [1024, 768], 'below-catch': [1024, 768],
  'race-comparison': [1009, 702],
};

(async () => {
  const browser = await launchChromium();
  try {
    for (const name of args.length ? args : Object.keys(SHOTS)) {
      const context = await browser.newContext({ deviceScaleFactor: 1 });
      const page = await context.newPage();
      const [width, height] = SIZES[name];
      await page.setViewportSize({ width, height });
      await page.goto(url);
      await page.waitForFunction(() => window.LongCatch && window.LongCatch.ready());
      await page.waitForTimeout(1500);
      const clip = await SHOTS[name](page);
      await page.mouse.move(width - 2, height - 2);  // no hover tooltip in the picture
      await page.waitForTimeout(400);
      await page.screenshot({ path: path.join(OUT, `${name}.png`), ...(clip ? { clip } : {}) });
      console.log('saved', name);
      await context.close();
    }
  } finally {
    await browser.close();
  }
})();
