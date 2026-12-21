// Trusted local lab only. Keep the evaluator outside the candidate directory.
// Playwright drives observable controls. Python independently parses the download.
import { chromium } from 'playwright';
import { readFileSync, statSync } from 'node:fs';

const { card, html, csv, rows, edited } = JSON.parse(readFileSync(0, 'utf8'));
const url = 'https://spire.invalid/';
const browser = await chromium.launch({
  executablePath: process.env.SPIRE_CHROMIUM || undefined,
  env: { PATH: process.env.PATH, HOME: process.env.HOME, LANG: 'C.UTF-8' },
  chromiumSandbox: true,
});
const context = await browser.newContext({ serviceWorkers: 'block' });
context.setDefaultTimeout(3000);
await context.routeWebSocket('**/*', socket => socket.close());
const page = await context.newPage();
context.on('page', popup => { if (popup !== page) void popup.close().catch(() => {}); });
await context.route('**/*', route => {
  const req = route.request();
  if (req.url() !== url || !req.isNavigationRequest()) return route.abort();
  return route.fulfill({
    contentType: 'text/html; charset=utf-8', body: html,
    headers: {
      'Content-Security-Policy': "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'",
    },
  });
});

const cells = page.locator('#grid textarea');
const upload = text => page.locator('#import').setInputFiles({
  name: 'notes.csv', mimeType: 'text/csv', buffer: Buffer.from(text),
});
async function checkGrid() {
  const expected = rows.flat();
  await cells.nth(expected.length - 1).waitFor();
  if (await cells.count() !== expected.length) throw new Error();
  for (const [i, value] of expected.entries()) {
    const cell = cells.nth(i);
    if (!await cell.isVisible() || await cell.inputValue() !== value) throw new Error();
  }
}

const report = { passed: false, check: 'Load the file through #import and render #grid.' };
try {
  await page.goto(url);
  await upload(csv);
  await checkGrid();
  if (card !== 'import') {
    report.check = 'Edit the second data field without changing the other cells.';
    await cells.nth(4).fill(edited);
    rows[1][1] = edited;
    await checkGrid();
  }
  if (card === 'persist' || card === 'boss') {
    report.check = 'Recover the edited grid after reload.';
    await page.reload();
    await checkGrid();
  }
  if (card === 'boss') {
    report.check = 'Reject an unterminated quote and keep the last valid grid.';
    const error = page.locator('#error');
    if (await error.isVisible() && (await error.innerText()).trim()) throw new Error();
    await upload('name,notes\r\nAda,"unclosed');
    await error.waitFor();
    if (!(await error.innerText()).trim()) throw new Error();
    await checkGrid();
  }
  if (card === 'export' || card === 'boss') {
    report.check = 'Download the edited CSV with #export.';
    const [download] = await Promise.all([
      page.waitForEvent('download'), page.locator('#export').click(),
    ]);
    const path = await download.path();
    if (statSync(path).size > 65536) throw new Error();
    report.output = new TextDecoder('utf-8', { fatal: true }).decode(readFileSync(path));
  }
  report.passed = true;
  report.check = 'Browser checks passed.';
} catch {
  // Return the failed step without reflecting candidate-controlled output.
} finally {
  await browser.close();
}
process.stdout.write(JSON.stringify(report));
