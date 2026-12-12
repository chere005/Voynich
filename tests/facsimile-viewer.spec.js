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
  await expect.poll(async () => (await page.locator('#folio-image').boundingBox()).width)
    .toBeCloseTo(page.viewportSize().width, 0);
  await page.locator('#zoom-in').click();
  await expect(page.locator('#zoom-value')).toHaveText('125%');
  await page.locator('#folio-next').click();
  await expect(page.locator('#toggle-boxes')).toBeEnabled();
  await expect(page.locator('.folio-word-layer')).toBeHidden();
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
