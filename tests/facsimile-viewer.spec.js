// Optional Playwright checks against the same URL mount as the hosted workspace.
const { test, expect } = require('playwright/test');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const path = require('node:path');

let server;
let base;
test.beforeAll(async () => {
  server = spawn('python3', ['-B', '-m', 'web', '--port', '0', '--base-path', '/voynich'], {
    cwd: path.resolve(__dirname, '..'), stdio: ['ignore', 'pipe', 'inherit'],
  });
  const [message] = await once(server.stdout, 'data');
  base = message.toString().match(/http:\/\/127\.0\.0\.1:\d+\/voynich\//)[0];
});
test.afterAll(() => server?.kill());
test.beforeEach(async ({ page }) => {
  await page.route('**/*', route => route.request().url().startsWith(base) ? route.continue() : route.abort());
});

async function expectScans(page, ...ids) {
  const stages = page.locator('#scan-spread .scan-stage:visible');
  await expect.poll(() => stages.evaluateAll(nodes => nodes
    .sort((a, b) => a.getBoundingClientRect().left - b.getBoundingClientRect().left)
    .map(node => node.dataset.scan))).toEqual(ids);
}

test('a wide viewer fits facing leaves, zooms and turns the whole spread', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 850 });
  await page.goto(base + 'facsimiles?page=1006078');
  await expectScans(page, '1006078');
  await page.locator('#toggle-transcript').click();
  await expectScans(page, '1006077', '1006078');
  await expect(page.locator('#folio-index')).toHaveText('Scans 4–5 of 213');
  const left = page.locator('[data-scan="1006077"] img');
  const right = page.locator('[data-scan="1006078"] img');
  const a = await left.boundingBox();
  const b = await right.boundingBox();
  expect(a.x + a.width).toBeLessThanOrEqual(b.x + 1);
  expect(a.y + a.height / 2).toBeCloseTo(b.y + b.height / 2, 0);
  const body = page.locator('#scan-body');
  await expect.poll(() => body.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  for (let i = 0; i < 4; i++) await page.locator('#zoom-in').click();
  expect((await left.boundingBox()).width).toBeCloseTo(a.width * 2, 0);
  expect((await right.boundingBox()).width).toBeCloseTo(b.width * 2, 0);
  await expect.poll(() => body.evaluate(el => el.scrollWidth > el.clientWidth)).toBe(true);
  await page.locator('#zoom-fit').click();
  expect((await left.boundingBox()).width).toBeCloseTo(a.width, 0);
  expect((await right.boundingBox()).width).toBeCloseTo(b.width, 0);
  await page.locator('#folio-next').click();
  await expectScans(page, '1006079', '1006080');
  await page.locator('#folio-prev').click();
  await expectScans(page, '1006077', '1006078');
});

test('Ctrl+wheel zooms the scan under the pointer and leaves ordinary scrolling alone', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 850 });
  await page.goto(base + 'facsimiles?page=1006078');
  await expectScans(page, '1006078');
  const zoom = page.locator('#zoom-value');
  const wheel = (selector, deltaY, ctrlKey = true) => page.locator(selector).evaluate((el, options) => {
    const { left, top, width, height } = el.getBoundingClientRect();
    const event = new WheelEvent('wheel', {
      ...options, clientX: left + width * .4, clientY: top + height * .4, bubbles: true, cancelable: true,
    });
    el.dispatchEvent(event);
    return event.defaultPrevented;
  }, { deltaY, ctrlKey });
  expect(await wheel('#folio-text', -100)).toBe(false);
  expect(await wheel('#folio-image', -100, false)).toBe(false);
  await expect(zoom).toHaveText('100%');
  expect(await wheel('#folio-image', -100)).toBe(true);
  await expect(zoom).toHaveText('125%');
  expect(await wheel('#folio-image', 100)).toBe(true);
  expect(await wheel('#folio-image', 100)).toBe(true);
  await expect(zoom).toHaveText('100%');

  await page.locator('#toggle-transcript').click();
  await expectScans(page, '1006077', '1006078');
  for (let i = 0; i < 4; i++) await page.locator('#zoom-in').click();
  const facing = page.locator('#facing-image');
  const before = await facing.boundingBox();
  const x = before.x + .4 * before.width;
  const y = before.y + .4 * before.height;
  await page.mouse.move(x, y);
  await page.keyboard.down('Control');
  await page.mouse.wheel(0, -100);
  await page.keyboard.up('Control');
  await expect(zoom).toHaveText('225%');
  const after = await facing.boundingBox();
  expect(Math.abs(after.x + .4 * after.width - x)).toBeLessThan(1);
  expect(Math.abs(after.y + .4 * after.height - y)).toBeLessThan(1);
  await expect(page.locator('#folio-image')).toHaveAttribute('alt', 'Manuscript scan 2r');
  for (let i = 0; i < 8; i++) expect(await wheel('#facing-image', -100)).toBe(true);
  await expect(zoom).toHaveText('400%');
  await expect(page.locator('#zoom-in')).toBeDisabled();
});

test('reflow preserves a linked word and a facing-page selection follows its own scan', async ({ page }) => {
  const wide = { width: 1440, height: 850 };
  await page.setViewportSize(wide);
  const link = base + 'facsimiles?folio=f2r&locus=f2r.1%2C%40P0&position=3&word=daiin';
  await page.goto(link);
  const sidebar = page.locator('#toggle-transcript');
  const word = page.locator('#folio-selected-word');
  await expect(word).toHaveText('daiin');
  await sidebar.click();
  await expectScans(page, '1006077', '1006078');
  await page.setViewportSize({ width: 375, height: 760 });
  await expectScans(page, '1006078');
  await page.setViewportSize(wide);
  await expectScans(page, '1006077', '1006078');
  await sidebar.click();
  await expectScans(page, '1006078');
  await expect(page).toHaveURL(link);
  await expect(word).toHaveText('daiin');
  await sidebar.click();
  const neighbor = page.locator('[data-scan="1006077"]');
  const box = neighbor.locator('.folio-word-box').first();
  await expect(box).toBeVisible();
  const scan = await neighbor.locator('img').boundingBox();
  const bounds = await box.boundingBox();
  // The first f1v word starts at (592, 1805) on its 2804 × 3797 canvas.
  expect((bounds.x - scan.x) / scan.width).toBeCloseTo(592 / 2804, 2);
  expect((bounds.y - scan.y) / scan.height).toBeCloseTo(1805 / 3797, 2);
  await box.click();
  await sidebar.click();
  await expectScans(page, '1006077');
  await expect(word).toHaveText('kchsy');
  await expect(page.locator('#folio-word-reference')).toContainText('f1v.1');
  await expect(page.locator('#open-source')).toHaveAttribute('href', /child_oid=1006077/);
});

test('choosing a word on the facing page keeps the selected box tier', async ({ page }) => {
  await page.goto(base + 'facsimiles?page=1006080');
  await page.locator('#folio-overlay-mode').selectOption('all');
  await page.locator('#toggle-transcript').click();
  const box = page.locator('[data-match="f2v.3.w2"]');
  await box.click();
  await expect(box).toHaveAttribute('aria-pressed', 'true');
  await page.locator('#toggle-transcript').click();
  await expectScans(page, '1006079');
  await expect(page.locator('#folio-overlay-mode')).toHaveValue('all');
  await expect(page.locator('#folio-selected-word')).toHaveText('chor');
});

test('the front cover remains alone with the sidebar collapsed', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 850 });
  await page.goto(base + 'facsimiles?page=1006074');
  await page.locator('#toggle-transcript').click();
  await expectScans(page, '1006074');
  await expect(page.locator('#folio-prev')).toBeDisabled();
});

test('word boxes and the EVA panel operate independently and preserve the selection', async ({ page }) => {
  await page.goto(base + 'facsimiles?folio=f1r');
  const boxes = page.locator('#toggle-boxes');
  const sidebar = page.locator('#toggle-transcript');
  const tier = page.locator('#folio-overlay-mode');
  const first = page.locator('.folio-word-box').first();
  await tier.selectOption('all');
  await sidebar.click();
  await expect(page.locator('#folio-text')).toBeHidden();
  await first.click();
  await expect(first).toHaveAttribute('aria-pressed', 'true');
  await boxes.click();
  await expect(first).toBeHidden();
  await sidebar.click();
  await expect(page.locator('#folio-selected-word')).toHaveText('fachys');
  await expect(tier).toHaveValue('off');
  await boxes.click();
  await expect(tier).toHaveValue('all');
  await expect(first).toHaveAttribute('aria-pressed', 'true');
  await tier.selectOption('off');
  await expect(boxes).toHaveAttribute('aria-pressed', 'false');
  await page.locator('#show-folio-word').click();
  await expect(boxes).toHaveAttribute('aria-pressed', 'true');
  await expect(first).toBeVisible();
});

test('fullscreen keeps both controls, zoom and navigation available', async ({ page }) => {
  await page.goto(base + 'facsimiles?page=1006203');
  const toggle = page.locator('#folio-fullscreen');
  await toggle.click();
  await expect(page.locator('#folio-view:fullscreen')).toBeVisible();
  await page.locator('#toggle-boxes').click();
  await page.locator('#toggle-transcript').click();
  await expectScans(page, '1006203');
  await expect.poll(async () => (await page.locator('#folio-image').boundingBox()).width)
    .toBeCloseTo(page.viewportSize().width, 0);
  await page.locator('#zoom-in').click();
  await expect(page.locator('#zoom-value')).toHaveText('125%');
  await page.locator('#folio-next').click();
  await expect(page.locator('#toggle-boxes')).toBeEnabled();
  await expectScans(page, '1006204');
  await expect(page.locator('.folio-word-layer:visible')).toHaveCount(0);
  await expect(page.locator('#folio-text')).toBeHidden();
  await expect(page.locator('#zoom-value')).toHaveText('100%');
  await page.keyboard.press('Escape');
  await expect(toggle).toHaveText('Full screen');
  await expect(toggle).toBeInViewport();
  await expect(page.locator('#folio-index')).toContainText('131 of 213');
});

test('fullscreen keyboard navigation survives a scan without mapped words', async ({ page }) => {
  await page.goto(base + 'facsimiles?folio=f1r');
  await page.locator('#folio-fullscreen').click();
  const boxes = page.locator('#toggle-boxes');
  await boxes.click();
  await page.keyboard.press('ArrowLeft');
  await expect(page.locator('#folio-text-status')).toHaveText('No ZL3b text for this scan.');
  await expect(boxes).toBeDisabled();
  await page.keyboard.press('ArrowRight');
  await expect(boxes).toBeEnabled();
  await expect(boxes).toHaveAttribute('aria-pressed', 'false');
  await boxes.click();
  await expect(page.locator('.folio-word-box').first()).toBeVisible();
});

test('a phone without native fullscreen can read a foldout and exit back to it', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 760 });
  await page.addInitScript(() => Object.defineProperty(document, 'fullscreenEnabled', { value: false }));
  await page.goto(base + 'facsimiles?page=1006229');
  const toggle = page.locator('#folio-fullscreen');
  await toggle.click();
  await expect(page.locator('#folio-dialog')).toBeVisible();
  await expect(page.locator('#folio-text-lines')).toBeInViewport();
  await page.locator('#toggle-transcript').click();
  await expect(page.locator('#zoom')).toBeInViewport();
  await toggle.click();
  await expect(page.locator('#folio-dialog')).toBeHidden();
  await expect(toggle).toBeInViewport();
  await expect(page.locator('#folio-title')).toContainText('85-86 foldout');
});
