// Record real subprocesses and the live offline dashboard, without an AI service.
import { chromium } from 'playwright'
import { execFileSync, spawn } from 'node:child_process'
import { mkdirSync, copyFileSync, mkdtempSync, rmSync } from 'node:fs'
import { dirname, join, relative, resolve } from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { tmpdir } from 'node:os'
import assert from 'node:assert/strict'
const root = dirname(dirname(fileURLToPath(import.meta.url)))
const dir = mkdtempSync(join(tmpdir(), 'gatehouse-video-'))
const repo = join(dir, 'gatehouse')
const bin = resolve(root, '.venv', 'bin')
const env = { ...process.env, CONTINUITY_HOME: join(dir, 'private'), PATH: bin + ':' + process.env.PATH }
mkdirSync(join(dir, 'demo'))
copyFileSync(join(root, 'demo', 'interrupt.py'), join(dir, 'demo', 'interrupt.py'))
const browser = await chromium.launch()
const size = { width: 1440, height: 936 }
const context = await browser.newContext({ viewport: size, recordVideo: { dir, size } })
const page = await context.newPage()
const frames = page.video()
const backdrop =
  '<!doctype html><html lang="en"><head><meta charset="utf-8"><style>' +
  'body{margin:0;background:#f7f5ee;color:#242424;padding:58px 72px;font:18px -apple-system,BlinkMacSystemFont,Arial,sans-serif}' +
  '.brand{display:flex;justify-content:space-between;font:600 15px Arial;letter-spacing:2.6px;color:#792d41}' +
  'h1{font:48px Georgia;letter-spacing:-1.4px;margin:23px 0 27px}' +
  '.console{background:#232424;border-radius:15px;color:#f6f2e8;padding:27px 34px;min-height:424px;box-shadow:0 15px 32px #281b1414}' +
  'pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:18px/1.5 Menlo,Consolas,monospace}.command{color:#f2c7cf;margin-bottom:17px}.exit{color:#f5b3be;margin-top:14px}' +
  'footer{color:#615e55;font-size:19px;line-height:1.5;margin-top:26px}' +
  '</style></head><body><div class="brand"><span>IKARUS &nbsp; / &nbsp; CONTINUITY</span><span id="step"></span></div><h1></h1><div class="console"><pre class="command"></pre><pre id="out"></pre><pre class="exit"></pre></div><footer></footer></body></html>'
const encode = (arg) => (arg.includes(' ') ? JSON.stringify(arg) : arg)
async function command(index, heading, args, caption, seconds, expected = 0, folder = dir) {
  await page.goto('about:blank')
  await page.setContent(backdrop)
  await page.evaluate(
    ({ index, heading, caption, display }) => {
      document.querySelector('#step').textContent = '0' + index + '  /  05     GATEHOUSE'
      document.querySelector('h1').textContent = heading
      document.querySelector('footer').textContent = caption
      document.querySelector('.command').textContent = display
    },
    { index, heading, caption, display: '$ ' + args.map(encode).join(' ') },
  )
  await page.waitForTimeout(380)
  const cp = spawn(args[0], args.slice(1), { cwd: folder, env, stdio: ['ignore', 'pipe', 'pipe'] })
  let output = '',
    errors = ''
  cp.stdout.setEncoding('utf8').on('data', (s) => {
    output += s
  })
  cp.stderr.setEncoding('utf8').on('data', (s) => {
    errors += s
  })
  const code = await new Promise((res, rej) => {
    cp.on('error', rej)
    cp.on('close', res)
  })
  assert.equal(code, expected, errors)
  assert(!output.includes(dir) && !output.includes(root))
  await page.evaluate(
    ({ output, code }) => {
      document.querySelector('#out').textContent = output.trimEnd()
      document.querySelector('.exit').textContent = code ? 'Process exited with code ' + code : ''
      if (document.documentElement.scrollHeight > innerHeight) {
        for (const node of document.querySelectorAll('pre')) node.style.fontSize = '16px'
      }
    },
    { output, code },
  )
  assert(
    await page.evaluate(() => document.documentElement.scrollHeight <= innerHeight),
    heading + ' overflow',
  )
  await page.waitForTimeout(seconds * 1000)
}
async function dashboard(name) {
  const dest = join(dir, name + '.html')
  execFileSync(
    'continuity',
    ['dashboard', '--task', 'Fix session expiry', '--budget', '2000', '-o', dest],
    { env, cwd: repo },
  )
  await page.goto(pathToFileURL(dest).href)
  await page.getByRole('heading', { name: 'Project overview' }).waitFor()
}
try {
  await command(
    1,
    'An editor stops during a checkpoint',
    ['python', 'demo/interrupt.py', 'gatehouse', '--yes'],
    'A synthetic editor exits inside a transaction. The last complete checkpoint remains on disk.',
    4.1,
    75,
  )
  await command(
    2,
    'Resume in a fresh process',
    ['continuity', 'handoff', '--to', 'codex', '--task', 'Fix session expiry', '--budget', '340'],
    'The target selects text guidance. No model is contacted. The saved claim and the failed check stay separate.',
    7,
    0,
    repo,
  )
  await dashboard('before')
  await page.waitForTimeout(3200)
  await page.locator('[data-page="checks"]').click()
  await page.getByText('Recorded evidence', { exact: true }).first().click()
  await page.waitForTimeout(3200)
  await command(
    3,
    'Replay the failed boundary check',
    ['continuity', 'verify', 'boundary', '--task', 'cutoff', '--yes'],
    'The authorized test really runs. The unchanged comparison still accepts a session at its expiry.',
    4.5,
    1,
    repo,
  )
  await command(
    4,
    'Apply the fixture repair and rerun both checks',
    ['continuity', 'demo', 'finish', 'gatehouse', '--yes'],
    'The built-in demo edits only its synthetic fixture. Each verified task now links to a fresh passing run.',
    5.6,
  )
  await command(
    5,
    'Inspect the change in Git',
    ['git', 'diff', '--', 'expiry.py'],
    'The lower bound rejects future timestamps. The strict upper bound rejects the exact deadline.',
    4,
    0,
    repo,
  )
  await dashboard('after')
  await page.getByText('No outstanding findings').waitFor()
  await page.waitForTimeout(3200)
  await page.locator('[data-page="failure"]').click()
  await page.getByText('Resolution history', { exact: true }).click()
  await page.getByText(/Cause · The comparison included/).waitFor()
  await page.getByText(/Evidence · run-/).waitFor()
  await page.waitForTimeout(4400)
  await page.locator('[data-page="actions"]').click()
  await page.getByText('Document the last valid second.', { exact: true }).waitFor()
  await page.waitForTimeout(3000)
  await context.close()
  const webm = await frames.path()
  const dest = join(root, 'docs', 'media', 'resume.mp4')
  execFileSync('ffmpeg', [
    '-loglevel',
    'error',
    '-y',
    '-i',
    webm,
    '-an',
    '-map_metadata',
    '-1',
    '-c:v',
    'libx264',
    '-preset',
    'medium',
    '-crf',
    '16',
    '-pix_fmt',
    'yuv420p',
    '-movflags',
    '+faststart',
    dest,
  ])
  console.log(relative(root, dest))
} finally {
  await browser.close()
  rmSync(dir, { recursive: true, force: true })
}
