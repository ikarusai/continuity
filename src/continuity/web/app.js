'use strict'
const byId = (id) => document.getElementById(id)
const snapshot = JSON.parse(byId('payload').textContent)
const { view: state } = snapshot
const content = byId('content')
const ns = 'http://www.w3.org/2000/svg'
const symbols = {
  overview: 'M3 3h7v8H3zM14 3h7v5h-7zM3 15h7v6H3zM14 12h7v9h-7z',
  timeline: 'M4 12a8 8 0 1 0 2-5M3 3v5h5M12 7v5l3 2',
  sessions: 'M8 4a3 3 0 1 0 .1 0M2 20v-2a6 5 0 0 1 12 0v2M16 4a3 3 0 0 1 0 6m1 3a5 5 0 0 1 5 5v2',
  tasks: 'M5 4h14v16H5zM8 11l3 3 5-6',
  actions: 'M4 7h13l-3-3m3 3-3 3M20 17H7l3 3m-3-3 3-3',
  decisions: 'M12 2 3 11l9 10 9-10zM9 11l2 2 4-4',
  memory: 'M12 6Q6 2 2 4v15q6-2 10 2 4-4 10-2V4q-4-2-10 2v15',
  files: 'M3 5h7l2 3h9v12H3ZM3 10h18',
  checks: 'M4 5h16v14H4zM8 9l3 3-3 3m5 0h3',
  failure: 'M12 3 2 21h20zM12 9v5m0 3v.1',
  branch: 'M6 3v12M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6M18 9q0 7-9 9',
  share: 'M13 4h7v7M20 4l-9 9M10 5H4v15h15v-6',
  next: 'M4 12h15m-6-6 6 6-6 6',
  carry: 'M4 5h16M4 12h10M4 19h6m6 0h4m-2-2v4',
  lock: 'M6 10h12v10H6zM8 10V7a4 4 0 0 1 8 0v3',
  success: 'M4 12l5 5L20 6',
  checkpoint: 'M5 21V4q4-3 8 0t7 0v10q-3 3-7 0t-8 0',
  clock: 'M12 3a9 9 0 1 0 .1 0M12 7v5l4 2',
  repository: 'M5 4q0-2 2-2h12v16H7a2 2 0 0 0 0 4h12M5 4v16M9 5v8l2-2 2 2V5',
}
function icon(name, size = 17) {
  const node = document.createElementNS(ns, 'svg')
  for (const [k, v] of Object.entries({
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    'stroke-width': 1.65,
    'stroke-linecap': 'round',
    'stroke-linejoin': 'round',
    'aria-hidden': true,
  }))
    node.setAttribute(k, v)
  const path = document.createElementNS(ns, 'path')
  path.setAttribute('d', symbols[name] || symbols.memory)
  node.append(path)
  return node
}
function el(tag, cls, ...children) {
  const node = document.createElement(tag)
  if (cls) node.className = cls
  node.append(...children.filter((item) => item !== null && item !== undefined))
  return node
}
const div = (cls, ...items) => el('div', cls, ...items)
const code = (text) => el('code', '', text)
const p = (text) => el('p', '', text)
function button(cls, action, ...children) {
  const node = el('button', cls, ...children)
  node.type = 'button'
  node.addEventListener('click', action)
  return node
}
const fmt = (n) => n.toLocaleString('en-US')
const cap = (text) => (text ? text[0].toUpperCase() + text.slice(1) : '')
const clock = (stamp) => stamp.slice(11, 19)
const humanTime = (stamp) =>
  new Date(stamp).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'UTC' }) +
  ' UTC'
const tone = (label) =>
  ['failed', 'unstable', 'review', 'error', 'stale', 'timeout', 'needs-review', 'reopened'].includes(label)
    ? 'bad'
    : ['passed', 'verified', 'current', 'open', 'developer', 'resolved'].includes(label)
      ? 'good'
      : ['pending', 'claimed', 'suggestion', 'unfinished'].includes(label)
        ? 'warn'
        : ''
const badge = (label) => el('span', 'pill ' + tone(label), cap(label))
const tags = (...items) => div('tags', ...items)
const active = state.records.filter((row) => row.state === 'active')
const memoryById = new Map(state.records.map((row) => [row.id, row]))
const changedByPath = new Map(state.git.files.map((file) => [file.path, file]))
const tasks = active.filter((row) => row.status)
const openTasks = tasks.filter((row) => row.status !== 'verified')
const activeSessions = state.sessions.filter((row) => !row.ended)
const latest = state.runs.filter((row) => row.latest || row.task_latest)
const checkpoints = state.checkpoints.filter((row) => row.worktree === state.worktree)
const checkpoint = checkpoints.at(-1)
const actions = (state.actions || []).filter((row) => row.worktree === state.worktree)
const pending = actions.filter((row) => row.status !== 'resolved')
const paths = new Map()
function mention(path, source) {
  if (!paths.has(path)) paths.set(path, new Set())
  if (source) paths.get(path).add(source)
}
state.git.files.forEach((f) => mention(f.path))
for (const row of [...active, ...activeSessions]) row.paths.forEach((path) => mention(path, row.id))
const titles = {
  'memory.add': 'Memory added',
  'memory.review': 'Suggestion reviewed',
  'memory.relink': 'Prerequisites reviewed',
  'memory.anchor': 'Observation reviewed',
  'experience.resolve': 'Resolution recorded',
  'experience.reopen': 'Item reopened',
  'session.start': 'Session started',
  'session.end': 'Session closed',
  'task.update': 'Task updated',
  'check.config': 'Check configured',
  'check.start': 'Verification started',
  'check.finish': 'Verification finished',
  failure: 'Attempt recorded',
  checkpoint: 'Checkpoint saved',
  init: 'Project initialized',
  settings: 'Budget updated',
  'policy.exclude': 'Exclusion added',
  recovery: 'Backup restored',
  migration: 'Storage upgraded',
}
const eventIcons = {
  session: 'sessions',
  task: 'tasks',
  check: 'checks',
  failure: 'failure',
  checkpoint: 'checkpoint',
  init: 'repository',
}
const pages = [
  ['overview', 'Overview'],
  ['timeline', 'Timeline'],
  ['sessions', 'Sessions', activeSessions.length],
  ['tasks', 'Tasks', openTasks.length],
  ['actions', 'Follow-ups', pending.length],
  ['decisions', 'Decisions'],
  ['memory', 'Memory'],
  ['files', 'Files'],
  ['checks', 'Checks', latest.filter((r) => !r.current).length],
  ['failure', 'Failed attempts'],
]
byId('repo').append(
  icon('repository', 18),
  el('strong', '', state.project_name),
  el('span', 'branch mono', icon('branch', 14), state.git.branch),
  el('span', 'mono', state.git.head?.slice(0, 9) || 'unborn'),
)
byId('local-title').prepend(icon('lock', 15))
byId('snapshot').textContent = humanTime(snapshot.generated)
document.title = state.project_name + ' · Continuity'
const nav = byId('navigation')
const mobileNav = byId('mobile-nav')
mobileNav.addEventListener('change', () => show(mobileNav.value))
for (const [key, title, count] of pages) {
  mobileNav.add(new Option(title, key))
  if (key === 'overview' || key === 'tasks' || key === 'checks')
    nav.append(
      div('nav-section', key === 'overview' ? 'Workspace' : key === 'tasks' ? 'Project' : 'Verification'),
    )
  const action = button(
    '',
    () => show(key),
    icon(key),
    title,
    count ? el('span', 'counter', String(count)) : null,
  )
  action.dataset.page = key
  nav.append(action)
}
function go(key, text = 'View all') {
  return button('link', () => show(key), text, icon('next', 14))
}
function panel(title, action, ...children) {
  return el('section', 'panel', div('split', el('h2', '', title), action), ...children)
}
function line(symbol, title, description, labels = [], status = null, more = null) {
  return div(
    'row',
    icon(symbol, 18),
    div(
      'grow',
      el('h3', '', title),
      description ? p(description) : null,
      labels.length ? tags(...labels.map(code)) : null,
      more,
    ),
    status ? badge(status) : null,
  )
}
function detail(title, lines) {
  if (!lines.length) return null
  return el('details', '', el('summary', '', title), ...lines.map(p))
}
function memoryRow(row) {
  const meta = [row.id, ...row.paths]
  const info = [
    row.why,
    row.rejected.length ? 'Rejected options · ' + row.rejected.join(', ') : null,
    row.depends_on.length ? 'Requires ' + row.depends_on.join(', ') : null,
    row.supersedes ? 'Replaces ' + row.supersedes : null,
    row.replaced_by ? 'Replaced by ' + row.replaced_by : null,
    row.progress_note,
    row.evidence ? 'Evidence ' + row.evidence : null,
    row.review.length ? 'Needs review · ' + row.review.join(', ') : null,
    row.topic ? ['Topic ' + row.topic, row.scope, row.value].filter(Boolean).join(' · ') : null,
    row.anchor
      ? 'Observed at ' +
        (row.anchor.commit?.slice(0, 12) || 'unborn') +
        (row.anchor.overlay ? ' with local changes' : '')
      : null,
  ].filter(Boolean)
  return line(
    row.status ? 'tasks' : row.kind === 'decision' ? 'decisions' : 'memory',
    row.text,
    row.status ? null : cap(row.kind) + ' · ' + row.authority,
    meta,
    row.state !== 'active' ? row.state : row.status || (row.review.length ? 'review' : null),
    detail('Details', info),
  )
}
function activity(items, short = false) {
  const list = el('ol', 'activity')
  for (const entry of items) {
    let name = titles[entry.type] || entry.type
    let symbol = eventIcons[entry.type.split('.')[0]] || 'memory'
    let style = ''
    if (entry.type === 'check.finish') {
      style = tone(entry.detail)
      symbol = style === 'good' ? 'success' : 'failure'
      name = 'Verification ' + entry.detail
    }
    if (entry.type === 'memory.add') {
      const row = memoryById.get(entry.subject)
      if (row) name = cap(row.kind) + ' added'
    }
    const label = [entry.subject, entry.type !== 'check.finish' ? entry.detail : null]
      .filter(Boolean)
      .join(' · ')
    const time = el('time', '', short ? clock(entry.time).slice(0, 5) : humanTime(entry.time))
    time.dateTime = entry.time
    time.title = entry.time
    list.append(
      el(
        'li',
        'entry',
        div('dot ' + style, icon(symbol, 15)),
        div(
          '',
          el('h3', '', name),
          p(label || 'Event ' + entry.seq),
          short ? null : tags(code('#' + entry.seq), code('tree ' + entry.worktree.slice(0, 7))),
        ),
        time,
      ),
    )
  }
  return list
}
function stat(symbol, title, value, suffix, caption, action) {
  return button(
    'stat',
    action,
    div('stat-title', icon(symbol), title),
    div('stat-value', String(value), el('span', '', suffix)),
    div('stat-caption', caption),
  )
}
function overview() {
  const passed = latest.filter((r) => r.current).length
  const context = stat(
    'carry',
    'Est. context',
    fmt(snapshot.tokens),
    ' / ' + fmt(snapshot.budget),
    '',
    openHandoff,
  )
  const gauge = el('progress', 'gauge')
  gauge.setAttribute('aria-label', 'Estimated token usage')
  gauge.max = snapshot.budget
  gauge.value = snapshot.tokens
  context.lastElementChild.append(gauge)
  const stats = div(
    'stats',
    stat(
      'tasks',
      'Open tasks',
      openTasks.length,
      ' / ' + tasks.length,
      state.tasks.verified + ' verified',
      () => show('tasks'),
    ),
    stat(
      'sessions',
      'Active sessions',
      activeSessions.length,
      '',
      state.worktree_count + ' Git worktree' + (state.worktree_count === 1 ? '' : 's'),
      () => show('sessions'),
    ),
    stat(
      'checks',
      'Current passes',
      passed,
      ' / ' + latest.length,
      latest.length ? latest.length - passed + ' to review' : 'No runs recorded',
      () => show('checks'),
    ),
    context,
  )
  content.append(stats)
  const resume = panel('Last checkpoint', checkpoint ? code('#' + checkpoint.seq) : null)
  if (checkpoint) {
    const active = pending.filter((a) => a.seq === checkpoint.seq)
    const note = active[0]?.text || checkpoint.note || 'No next step recorded.'
    const extra = active.length
      ? [checkpoint.note, ...active.slice(1).map((a) => a.text)].filter(Boolean).join(' · ')
      : ''
    resume.append(
      div('callout', p(note), extra ? p(extra) : null),
      div('sub', humanTime(checkpoint.time) + (checkpoint.session ? '  ·  ' + checkpoint.session : '')),
    )
    if (pending.length > active.length) resume.append(go('actions', 'Open follow-ups · ' + pending.length))
  } else resume.append(p('Run continuity checkpoint to save a point to resume from.'))
  const issues = panel(
    'Needs review',
    el('span', 'sub', state.reviews.length + (state.reviews.length === 1 ? ' finding' : ' findings')),
  )
  const reasons = {
    'stale-checkpoint': 'Checkpoint is out of date',
    'check-failed': 'Check needs attention',
    overlap: 'Overlapping edits',
    'working-overlap': 'Worktree overlap',
    contradiction: 'Conflicting instructions',
    'stale-evidence': 'Evidence is stale',
    'stale-session': 'Session needs an update',
    'unfinished-check': 'Missing test result',
  }
  const rows = state.reviews.map((r) =>
    line('failure', reasons[r.code] || cap(r.code.replaceAll('-', ' ')), r.message, [...r.ids, ...r.paths]),
  )
  if (!rows.length)
    issues.append(line('success', 'No outstanding findings', 'Only the recorded scope has been checked.'))
  issues.append(...rows.slice(0, 3))
  if (rows.length > 3)
    issues.append(
      el('details', '', el('summary', '', rows.length - 3 + ' more findings'), ...rows.slice(3)),
    )
  const work = panel('Open work', go('tasks'), ...openTasks.slice(0, 4).map(memoryRow))
  if (!openTasks.length) work.append(p('No open tasks recorded.'))
  const recent = panel(
    'Recent activity',
    go('timeline', 'Timeline'),
    activity([...state.timeline].reverse().slice(0, 7), true),
  )
  const files = panel('Relevant files', go('files'), ...Array.from(paths.keys()).slice(0, 4).map(fileRow))
  if (!paths.size) files.append(p('No changed files or active references.'))
  content.append(div('grid', div('stack', resume, issues, work), div('stack', recent, files)))
}
function fileRow(path) {
  const f = changedByPath.get(path)
  return line(
    'files',
    path,
    f
      ? 'Git ' + f.status.trim() + ' · fingerprint ' + f.fingerprint.slice(0, 13)
      : 'Referenced in project memory',
    [...paths.get(path)],
    f ? 'changed' : 'cited',
  )
}
function checkRow(run) {
  const statuses = run.results.map(
    (r) => r.name + ' · ' + r.outcome + ' · exit ' + (r.exit ?? 'unknown') + ' · ' + r.elapsed_ms + ' ms',
  )
  const text = [run.task && 'Task ' + run.task, ...statuses, ...run.stale].filter(Boolean).join('  /  ')
  const info = run.results
    .flatMap((r) => [r.excerpt, r.output_hash ? 'Output SHA-256 ' + r.output_hash : null])
    .filter(Boolean)
  if (run.previous)
    info.unshift(
      'Previous ' +
        run.previous.id +
        ' ' +
        run.previous.outcome +
        ' · same snapshot ' +
        run.previous.same_tree +
        ' · same commands ' +
        run.previous.same_commands,
    )
  return line(
    'checks',
    run.id + ' · ' + run.checks.map((c) => c.name).join(', '),
    text,
    [run.git.head?.slice(0, 9) || 'unborn', humanTime(run.time)],
    run.stale.length && run.outcome === 'passed' ? 'stale' : run.outcome,
    detail('Recorded evidence', info),
  )
}
function experienceRow(row) {
  const fix = row.resolution
  const info = [
    row.failed_run ? 'Observed failure · ' + row.failed_run : null,
    fix?.cause ? 'Cause · ' + fix.cause : null,
    fix ? 'Resolution · ' + fix.why : null,
    fix ? (fix.evidence ? 'Evidence · ' + fix.evidence : 'Developer review') : null,
    row.regression ? 'Failed again · ' + row.regression : null,
    row.status === 'reopened' && row.reopening ? row.reopening.why : null,
    row.retested_by ? 'Retested · ' + row.retested_by + ' · Resolution unconfirmed' : null,
  ].filter(Boolean)
  return line(
    row.error ? 'failure' : 'actions',
    row.error || row.text,
    row.error ? 'Tried ' + row.attempt + ' · ' + row.outcome_text : null,
    [row.id, row.task, ...row.paths, humanTime(row.time)].filter(Boolean),
    row.status === 'open' ? 'pending' : row.status,
    detail('Resolution history', info),
  )
}
function listPage(key) {
  const lists = {
    timeline: [[...state.timeline].reverse(), null],
    sessions: [
      [...state.sessions].reverse(),
      (row) =>
        line(
          'sessions',
          row.agent + ' · ' + row.id,
          'Opened ' + humanTime(row.time) + (row.ended ? ' · Closed ' + humanTime(row.ended) : ''),
          [row.head?.slice(0, 9) || 'unborn', 'tree ' + row.worktree.slice(0, 7), ...row.paths],
          row.ended ? 'closed' : 'open',
        ),
    ],
    tasks: [tasks, memoryRow],
    actions: [[...actions].reverse(), experienceRow],
    decisions: [state.records.filter((r) => r.kind === 'decision').reverse(), memoryRow],
    memory: [state.records.filter((r) => !r.status && r.kind !== 'decision').reverse(), memoryRow],
    files: [[...paths.keys()], fileRow],
    checks: [state.runs, checkRow],
    failure: [[...state.failures].reverse(), experienceRow],
  }
  const [items, draw] = lists[key]
  const filter = el('input')
  filter.type = 'search'
  filter.placeholder = 'Filter ' + pages.find((item) => item[0] === key)[1].toLowerCase() + '…'
  filter.setAttribute('aria-label', filter.placeholder)
  const area = el('section', 'panel')
  const total = el('span', 'sub')
  total.setAttribute('role', 'status')
  const searchable = items.map((row) => JSON.stringify(row).toLowerCase())
  const more = button(
    'link',
    () => {
      limit += 100
      update()
    },
    'Show more',
  )
  more.hidden = true
  let limit = 100
  const update = () => {
    const query = filter.value.trim().toLowerCase()
    const matching = query ? items.filter((_, i) => searchable[i].includes(query)) : items
    const rows = matching.slice(0, limit)
    more.hidden = rows.length === matching.length
    total.textContent =
      (more.hidden ? '' : rows.length + ' shown · ') + matching.length + ' of ' + items.length
    area.replaceChildren()
    if (!rows.length) area.append(div('empty', items.length ? 'No matches.' : 'No entries recorded yet.'))
    else if (key === 'timeline') area.append(activity(rows))
    else area.append(...rows.map(draw))
  }
  filter.addEventListener('input', () => {
    limit = 100
    update()
  })
  content.append(div('toolbar', filter, total), area, more)
  update()
}
function show(key, focus = true) {
  mobileNav.value = key
  const title = pages.find((row) => row[0] === key)[1]
  for (const node of nav.querySelectorAll('button')) {
    if (node.dataset.page === key) node.setAttribute('aria-current', 'page')
    else node.removeAttribute('aria-current')
  }
  const label = key === 'overview' ? 'Project overview' : title
  const top = div(
    'eyebrow',
    'Event ' + state.revision + '  /  ' + (key === 'overview' ? 'Workspace' : state.project_name),
  )
  content.replaceChildren(
    div(
      'title-row',
      div('', top, el('h1', '', label)),
      div('title-icon', icon('clock', 15), 'Snapshot · ' + clock(snapshot.generated) + ' UTC'),
    ),
  )
  if (key === 'overview') overview()
  else listPage(key)
  if (focus) {
    content.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  }
}
const dialog = byId('dialog')
function openHandoff() {
  byId('preview').textContent = snapshot.bundle
  byId('handoff-size').textContent =
    fmt(snapshot.tokens) +
    ' estimated tokens · ' +
    snapshot.counter +
    ' · ' +
    snapshot.omitted +
    ' items omitted'
  byId('copied').textContent = 'Review before sharing.'
  dialog.showModal()
}
byId('handoff').append(icon('share', 16))
byId('handoff').addEventListener('click', openHandoff)
byId('close').addEventListener('click', () => dialog.close())
byId('copy').addEventListener('click', async () => {
  try {
    await navigator.clipboard.writeText(snapshot.bundle)
    byId('copied').textContent = 'Handoff copied.'
  } catch {
    const range = document.createRange()
    range.selectNodeContents(byId('preview'))
    const selection = window.getSelection()
    selection.removeAllRanges()
    selection.addRange(range)
    byId('copied').textContent = 'Text selected. Use your copy shortcut.'
  }
})
show('overview', false)
