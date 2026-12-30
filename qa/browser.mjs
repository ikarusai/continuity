import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { mkdtempSync, readFileSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { chromium } from 'playwright'
import AxeBuilder from '@axe-core/playwright'

const root = dirname(dirname(fileURLToPath(import.meta.url)))
const scratch = mkdtempSync(join(tmpdir(), 'continuity-browser-'))
const repo = join(scratch, 'gatehouse')
const env = { ...process.env, CONTINUITY_HOME: join(scratch, 'private') }
const python =
  process.env.CONTINUITY_PYTHON ||
  resolve(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
function run(...args) {
  return execFileSync(python, args, { cwd: root, env, encoding: 'utf8' })
}
const cli = (...args) => run('-m', 'continuity', '--repo', repo, ...args)
const save = process.argv.includes('--screenshots')
const errors = []
const browser = await chromium.launch()
try {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 1024 },
    deviceScaleFactor: 1,
  })
  const page = await context.newPage()
  page.on('pageerror', (e) => errors.push(e.message))
  page.on('console', (message) => {
    if (message.type() === 'error') errors.push(message.text())
  })
  page.on('request', (req) => {
    if (!req.url().startsWith('file:')) errors.push('Unexpected network request')
  })
  const shot = async (name, all = false) => {
    if (save) await page.screenshot({ path: join(root, 'docs/media', name + '.png'), fullPage: all })
  }
  const open = async (name, directory = repo) => {
    const output = join(scratch, name + '.html')
    run(
      '-m',
      'continuity',
      '--repo',
      directory,
      'dashboard',
      '--task',
      'Fix session expiry',
      '--budget',
      '2000',
      '--output',
      output,
    )
    const html = readFileSync(output, 'utf8')
    assert(!html.includes(scratch))
    await page.goto(pathToFileURL(output).href)
    await page.getByRole('heading', { name: 'Project overview' }).waitFor()
  }
  const select = async (name) => {
    if (await page.locator('#mobile-nav').isVisible()) await page.locator('#mobile-nav').selectOption(name)
    else await page.locator('[data-page="' + name + '"]').click()
    assert.equal(await page.locator('nav [aria-current="page"]').getAttribute('data-page'), name)
  }
  const accessible = async () => {
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    const violations = results.violations.map((v) => ({ id: v.id, nodes: v.nodes.map((n) => n.target) }))
    assert.deepEqual(violations, [])
  }
  run('demo/replay.py', 'start', repo, '--yes')
  await open('before')
  await page.getByText('Overlapping edits', { exact: true }).waitFor()
  await page.getByText('Verification failed', { exact: true }).waitFor()
  await shot('dashboard')
  await accessible()
  const expected = cli('context', '--task', 'Fix session expiry', '--budget', '2000')
  await page.getByRole('button', { name: 'View handoff' }).click()
  assert.equal(await page.locator('#preview').textContent(), expected)
  await accessible()
  // Substitute an in-memory clipboard so the test never overwrites a developer's clipboard.
  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (text) => {
          if (window.testCopy) throw new Error('clipboard unavailable')
          window.testCopy = text
        },
      },
    })
  })
  await page.getByRole('button', { name: 'Copy handoff' }).click()
  await page.getByText('Handoff copied.', { exact: true }).waitFor()
  assert.equal(await page.evaluate(() => window.testCopy), expected)
  await page.getByRole('button', { name: 'Copy handoff' }).click()
  await page.getByText('Text selected. Use your copy shortcut.').waitFor()
  assert.equal(await page.evaluate(() => window.getSelection().toString().trimEnd()), expected.trimEnd())
  await page.keyboard.press('Escape')
  assert.equal(await page.locator('dialog').isVisible(), false)
  for (const key of [
    'timeline',
    'tasks',
    'actions',
    'sessions',
    'decisions',
    'memory',
    'files',
    'failure',
    'checks',
  ]) {
    await select(key)
    const input = page.getByRole('searchbox')
    await input.fill('NO_SUCH_ENTRY')
    await page.getByText('No matches.').waitFor()
    await input.clear()
    assert((await page.locator('main .row, main .entry').count()) > 0)
    await accessible()
  }
  await page.getByText('Recorded evidence', { exact: true }).first().click()
  await page
    .getByText(/AssertionError/)
    .first()
    .waitFor()
  await shot('checks')
  await accessible()
  await page.setViewportSize({ width: 390, height: 844 })
  for (const key of [
    'overview',
    'timeline',
    'decisions',
    'sessions',
    'tasks',
    'actions',
    'files',
    'memory',
    'checks',
    'failure',
  ]) {
    await select(key)
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), key + ' overflow')
    if (key === 'overview') {
      await shot('mobile')
      await accessible()
    }
  }
  await page.setViewportSize({ width: 1440, height: 1024 })
  run('demo/replay.py', 'finish', repo, '--yes')
  await open('after')
  await page.getByText('No outstanding findings').waitFor()
  await shot('resumed')
  assert.equal(JSON.parse(cli('status', '--json')).tasks.verified, 2)
  await select('failure')
  await page.getByText('Resolved', { exact: true }).waitFor()
  await page.getByText('Resolution history', { exact: true }).click()
  await page.getByText(/Cause · The comparison included/).waitFor()
  await page.getByText(/Evidence · run-/).waitFor()
  await accessible()
  await shot('resolution')
  await select('actions')
  await page.getByText('Document the last valid second.', { exact: true }).waitFor()
  await page.getByText('Pending', { exact: true }).waitFor()
  await accessible()
  cli('record', 'hostile', 'task', '</script><img src=https://example.invalid onerror=alert(1)>')
  await open('attack')
  await select('tasks')
  assert.equal(await page.locator('img,iframe').count(), 0)
  const empty = join(scratch, 'empty')
  execFileSync('git', ['init', '-q', '-b', 'main', empty], { env })
  run('-m', 'continuity', '--repo', empty, 'init')
  await open('empty', empty)
  await page.getByText('No open tasks recorded.').waitFor()
  await select('sessions')
  await page.getByText('No entries recorded yet.').waitFor()
  run(
    '-c',
    [
      'import sys',
      'from continuity.project import Project',
      'p = Project(sys.argv[1])',
      'for i in range(123):',
      '    p.record(f"task-{i}", "task", f"Sample task number {i}")',
    ].join('\n'),
    empty,
  )
  await open('many', empty)
  await select('tasks')
  assert.equal(await page.locator('main .row').count(), 100)
  await page.getByRole('searchbox').fill('number 122')
  assert.equal(await page.locator('main .row').count(), 1)
  await page.getByRole('searchbox').clear()
  await page.getByRole('button', { name: 'Show more' }).click()
  assert.equal(await page.locator('main .row').count(), 123)
  await select('timeline')
  assert.equal(await page.locator('main .entry').count(), 100)
  await page.getByRole('button', { name: 'Show more' }).click()
  assert.equal(await page.locator('main .entry').count(), 124)
  assert.deepEqual(errors, [])
  console.log(
    'Passed · desktop and mobile navigation, snapshot parity, offline and hostile data, WCAG rules, interrupted and resumed checks',
  )
} finally {
  await browser.close()
  rmSync(scratch, { recursive: true, force: true })
}
