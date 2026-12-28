// `claude plugin test mod`: the mod's requests against the engine's own chain, the world beneath mocked (files in a map,
// mv as a rename in that map, the prompt box, the commands run).
import { expect, mock, test } from 'claude-code/testing'
import type { AgentInfo, On } from 'claude-code'

const DIR = '/run/user/test/sala/mod'

type World = {
  files: Map<string, string>
  commands: { command: string; args: string }[]
  draft: string
  agents: AgentInfo[]
  fills: { text: string; mode: string }[]
  dialog: boolean
  // what a command run answers (a rejection: the promise rejects)
  answer: () => Promise<{ text?: string }>
  replied: (reqid: string) => Promise<Record<string, unknown>>
}

const agent = (id: string, status: AgentInfo['status'], type = 'general-purpose', description = 'a task'): AgentInfo => ({
  id,
  status,
  type,
  description,
})

function world(on: On, sessionId = 'S1'): World {
  const w: World = { files: new Map(), commands: [], draft: '', agents: [], fills: [], dialog: false, answer: async () => ({}), replied: async () => ({}) }
  const waiters = new Map<string, (v: Record<string, unknown>) => void>()
  mock.env(on, { XDG_RUNTIME_DIR: '/run/user/test', HOME: '/home/t' })
  on('session.id', () => ({ value: sessionId }))
  on('clock.now', () => ({ value: 1_700_000_000_000 }))
  on('prompt.read', () => ({ value: { text: w.draft, cursor: w.draft.length } }))
  on('fs.read', ($, e) => {
    const text = w.files.get(e.path)
    if (text === undefined) throw new Error(`ENOENT: ${e.path}`)
    return { value: text }
  })
  // the engine's own answer of $.prompt.fill: the box takes the text as the CLI does (hidden code points dropped), a dialog refuses it
  on('prompt.fill', ($, e) => {
    if (w.dialog) return { isFilled: false, refusal: 'dialog', text: w.draft, cursor: w.draft.length }
    w.fills.push({ text: e.text, mode: e.mode })
    const text = e.text.replace(/[\u200b\u0000\u0007\u001b]/g, '')
    w.draft = e.mode === 'append' || e.mode === 'insert' ? w.draft + text : text
    return { isFilled: true, text: w.draft, cursor: w.draft.length }
  })
  on('fs.write', ($, e) => {
    w.files.set(e.path, e.text)
    return { value: undefined }
  })
  on('process.run', ($, e) => {
    const [cmd, , from, to] = e.argv
    if (cmd === 'mv' && from !== undefined && to !== undefined) {
      const text = w.files.get(from)
      if (text === undefined) return { value: { exitCode: 1, stdout: '', stderr: 'missing', isStdoutTruncated: false, isStderrTruncated: false } }
      w.files.delete(from)
      w.files.set(to, text)
      const m = /\.([A-Za-z0-9_-]+)\.reply\.json$/.exec(to)
      if (m?.[1]) waiters.get(m[1])?.(JSON.parse(text) as Record<string, unknown>)
      if (to.endsWith(`/${sessionId}.json`)) waiters.get('stamp')?.(JSON.parse(text) as Record<string, unknown>)
      if (to.endsWith('.reload.json')) waiters.get('reload-state')?.(JSON.parse(text) as Record<string, unknown>)
    }
    if (cmd === 'rm') {
      w.files.delete(e.argv[2] ?? '')
      if (e.argv[2]?.endsWith('.reload.json.begun')) waiters.get('mark-gone')?.({})
    }
    return { value: { exitCode: 0, stdout: '', stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('agent.list', () => ({ value: w.agents }))
  on('classic.Stop', () => ({}))
  on('turn.start', ($, e) => ({ turnId: e.turnId }))
  on('turn.complete', () => ({ text: '' }))
  on('session.start', ($, e) => ({ cwd: e.cwd }))
  on('command.run', ($, e) => {
    w.commands.push({ command: e.command, args: e.args })
    waiters.get(`cmd:${e.command}`)?.({})
    return w.answer()
  })
  w.replied = reqid =>
    new Promise(resolve => {
      waiters.set(reqid, resolve)
    })
  return w
}

const peer = (text: string) => ({ origin: { kind: 'peer' as const }, text })

test('draft: the prompt box text comes back, the line never reaches the transcript', async ($, on) => {
  const w = world(on)
  w.draft = 'half a thought'
  const reply = w.replied('r1')
  const got = await $.session.receive(peer('[sala-mod] draft r1\n(an automatic control line)'))
  expect(got).toEqual({ consumed: 'sala: draft request r1' })
  expect(await reply).toEqual({ reqid: 'r1', ok: true, text: 'half a thought' })
  expect(w.files.has(`${DIR}/S1.r1.reply.json`)).toBe(true)
})

// the payload sala wrote for a fill request, the file the mod reads and removes
const payload = (w: World, reqid: string, body: unknown) =>
  w.files.set(`${DIR}/S1.${reqid}.fill.json`, typeof body === 'string' ? body : JSON.stringify(body))

test('fill: the text and mode come from the payload file, the box takes it, the answer is the engine\'s and the payload is gone', async ($, on) => {
  const w = world(on)
  const text = 'line "one"\nline two \\ \u200b\uD55C\uAD6D\uC5B4 \u{1F389}'
  payload(w, 'f1', { text, mode: 'replace' })
  const reply = w.replied('f1')
  expect(await $.session.receive(peer('[sala-mod] fill f1\n(an automatic control line)'))).toEqual({ consumed: 'sala: fill request f1' })
  const got = await reply
  expect(got).toMatchObject({ reqid: 'f1', ok: true, isFilled: true, text: 'line "one"\nline two \\ \uD55C\uAD6D\uC5B4 \u{1F389}' })
  expect(w.fills).toEqual([{ text, mode: 'replace' }])
  expect(w.files.has(`${DIR}/S1.f1.fill.json`)).toBe(false)
})

test('fill: an empty insert is the probe: nothing changes, the box and no refusal come back', async ($, on) => {
  const w = world(on)
  w.draft = 'owner words'
  payload(w, 'f2', { text: '', mode: 'insert' })
  const reply = w.replied('f2')
  await $.session.receive(peer('[sala-mod] fill f2'))
  expect(await reply).toEqual({ reqid: 'f2', ok: true, isFilled: true, text: 'owner words', cursor: 11 })
  expect(w.draft).toBe('owner words')
})

// the kit's engine strips a cause a hook writes itself (only the engine's own `next` answer carries one), so the `refusal: 'dialog'` of a
// real session is measured in a real pane, not here; what is held here is that a refusal's `isFilled: false` and the untouched draft
// reach the reply as they are, with no `refusal` key made up
test('fill: a refused fill is passed on as the engine says it, the draft untouched', async ($, on) => {
  const w = world(on)
  w.draft = 'kept'
  w.dialog = true
  payload(w, 'f3', { text: 'new', mode: 'replace' })
  const reply = w.replied('f3')
  await $.session.receive(peer('[sala-mod] fill f3'))
  expect(await reply).toEqual({ reqid: 'f3', ok: true, isFilled: false, text: 'kept', cursor: 4 })
  expect(w.draft).toBe('kept')
})

test('fill: no payload, a payload that is not JSON, a text that is not text and a mode not known are all refused and fill nothing', async ($, on) => {
  const w = world(on)
  const cases: [string, unknown][] = [
    ['g1', undefined],
    ['g2', '{not json'],
    ['g3', { text: 5, mode: 'replace' }],
    ['g4', { text: 'x', mode: 'swap' }],
    ['g5', { mode: 'replace' }],
  ]
  for (const [id, body] of cases) {
    if (body !== undefined) payload(w, id, body)
    const reply = w.replied(id)
    await $.session.receive(peer(`[sala-mod] fill ${id}`))
    expect(await reply).toEqual({ reqid: id, ok: false, reason: 'payload' })
  }
  expect(w.fills).toEqual([])
})

test('fill: a payload with no mode is a replace', async ($, on) => {
  const w = world(on)
  w.draft = 'before'
  payload(w, 'f4', { text: 'after' })
  const reply = w.replied('f4')
  await $.session.receive(peer('[sala-mod] fill f4'))
  expect((await reply).text).toBe('after')
  expect(w.fills).toEqual([{ text: 'after', mode: 'replace' }])
})

test('exit: refused over a draft, refused while a background shell runs, else answered ok and /exit run', async ($, on) => {
  const w = world(on)
  w.draft = 'unsent words'
  let reply = w.replied('e1')
  await $.session.receive(peer('[sala-mod] exit e1'))
  expect(await reply).toEqual({ reqid: 'e1', ok: false, reason: 'draft', text: 'unsent words' })

  w.draft = ''
  await $.classic.Stop({
    stop_hook_active: false,
    background_tasks: [{ id: 't1', type: 'shell', status: 'running', description: 'sleep', command: 'sleep 600' }],
  })
  reply = w.replied('e2')
  await $.session.receive(peer('[sala-mod] exit e2'))
  expect(await reply).toEqual({ reqid: 'e2', ok: false, reason: 'background', tasks: ['shell running'] })

  await $.classic.Stop({ stop_hook_active: false, background_tasks: [] })
  reply = w.replied('e3')
  const exited = w.replied('cmd:exit')
  await $.session.receive(peer('[sala-mod] exit e3'))
  expect(await reply).toEqual({ reqid: 'e3', ok: true })
  await exited
  expect(w.commands.some(c => c.command === 'exit')).toBe(true)
  expect(w.commands.filter(c => c.command === 'exit').length).toBe(1)
})

test('exit: refused while a turn runs (a subagent turn too), answered ok once every turn has completed', async ($, on) => {
  const w = world(on)
  const done = (turnId: string) => ({ answer: '', durationMs: 1, isAborted: false, reason: 'answer' as const, turnId })
  w.agents = [agent('a1', 'running', 'builder', 'Build the package move')]
  await $.turn.start({ text: 'a message from a peer', turnId: 'T1' })
  await $.turn.start({ text: '', turnId: 'A1', agentId: 'a1' })
  let reply = w.replied('t1')
  await $.session.receive(peer('[sala-mod] exit t1'))
  expect(await reply).toEqual({
    reqid: 't1',
    ok: false,
    reason: 'turn',
    holders: 'the main loop; subagent builder: Build the package move',
  })

  await $.turn.complete(done('T1'))
  reply = w.replied('t2')
  await $.session.receive(peer('[sala-mod] exit t2'))
  expect(await reply).toEqual({ reqid: 't2', ok: false, reason: 'turn', holders: 'subagent builder: Build the package move' })

  await $.turn.complete({ ...done('A1'), agentId: 'a1' })
  reply = w.replied('t3')
  const exited = w.replied('cmd:exit')
  await $.session.receive(peer('[sala-mod] exit t3'))
  expect(await reply).toEqual({ reqid: 't3', ok: true })
  await exited
  expect(w.commands.filter(c => c.command === 'exit').length).toBe(1)
})

test('exit: a turn a crashed process left open does not outlive a session start', async ($, on) => {
  const w = world(on)
  await $.turn.start({ text: '', turnId: 'T9' })
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  const reply = w.replied('s1')
  await $.session.receive(peer('[sala-mod] exit s1'))
  expect(await reply).toEqual({ reqid: 's1', ok: true })
})

test('exit: a turn that never completed does not outlive the main loop stopping with nothing in flight', async ($, on) => {
  const w = world(on)
  await $.turn.start({ text: '', turnId: 'T1' })
  await $.turn.start({ text: '', turnId: 'A1' })
  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer' as const, turnId: 'T1' })
  // A1 never completes; the main loop stops with no background task
  await $.classic.Stop({ stop_hook_active: false, background_tasks: [] })
  const reply = w.replied('z1')
  const exited = w.replied('cmd:exit')
  await $.session.receive(peer('[sala-mod] exit z1'))
  expect(await reply).toEqual({ reqid: 'z1', ok: true })
  await exited
})

const SHELL = { id: 't1', type: 'shell', status: 'running', description: 'sleep', command: 'sleep 600' }

test('exit: a stop with a shell attached leaves a running subagent turn alone, and names it', async ($, on) => {
  const w = world(on)
  w.agents = [agent('a2', 'running', 'builder', 'Build the release')]
  await $.turn.start({ text: '', turnId: 'A2', agentId: 'a2' })
  await $.classic.Stop({ stop_hook_active: false, background_tasks: [SHELL] })
  const reply = w.replied('z2')
  await $.session.receive(peer('[sala-mod] exit z2'))
  expect(await reply).toEqual({ reqid: 'z2', ok: false, reason: 'turn', holders: 'subagent builder: Build the release' })
})

test('exit: a stop with a shell attached drops a main-loop turn that never completed (the shell never lets "nothing in flight" come)', async ($, on) => {
  const w = world(on)
  await $.turn.start({ text: '', turnId: 'T3' })
  await $.classic.Stop({ stop_hook_active: false, background_tasks: [SHELL] })
  const reply = w.replied('z3')
  await $.session.receive(peer('[sala-mod] exit z3'))
  // the turn is gone; what refuses is the shell itself
  expect(await reply).toEqual({ reqid: 'z3', ok: false, reason: 'background', tasks: ['shell running'] })
})

test('exit: an agent turn the engine lists as ended does not refuse; one it does not list does', async ($, on) => {
  const w = world(on)
  w.agents = [agent('a4', 'killed', 'builder', 'Interrupted build')]
  await $.turn.start({ text: '', turnId: 'A4', agentId: 'a4' })
  await $.turn.start({ text: '', turnId: 'A5', agentId: 'a5' })
  await $.classic.Stop({ stop_hook_active: false, background_tasks: [SHELL] })
  let reply = w.replied('z4')
  await $.session.receive(peer('[sala-mod] exit z4'))
  // a4 ended (killed); a5 is in no list (its task dropped) and may still run: kept, named by its id
  expect(await reply).toEqual({ reqid: 'z4', ok: false, reason: 'turn', holders: 'subagent a5' })

  w.agents = [agent('a4', 'killed'), agent('a5', 'completed')]
  reply = w.replied('z5')
  await $.session.receive(peer('[sala-mod] exit z5'))
  expect(await reply).toEqual({ reqid: 'z5', ok: false, reason: 'background', tasks: ['shell running'] })
})

test('busy: the exit gates with nothing exited and the draft not read', async ($, on) => {
  const w = world(on)
  w.draft = 'unsent words'
  w.agents = [agent('a6', 'running', 'general-purpose', 'Review a PR')]
  await $.turn.start({ text: '', turnId: 'A6', agentId: 'a6' })
  let reply = w.replied('b1')
  await $.session.receive(peer('[sala-mod] busy b1'))
  expect(await reply).toEqual({ reqid: 'b1', ok: false, reason: 'turn', holders: 'subagent general-purpose: Review a PR' })

  await $.turn.complete({ answer: '', durationMs: 1, isAborted: false, reason: 'answer' as const, turnId: 'A6', agentId: 'a6' })
  // a draft is no busy: only a turn or background work is
  reply = w.replied('b2')
  await $.session.receive(peer('[sala-mod] busy b2'))
  expect(await reply).toEqual({ reqid: 'b2', ok: true })
  expect(w.commands.filter(c => c.command === 'exit').length).toBe(0)

  await $.classic.Stop({ stop_hook_active: false, background_tasks: [SHELL] })
  reply = w.replied('b3')
  await $.session.receive(peer('[sala-mod] busy b3'))
  expect(await reply).toEqual({ reqid: 'b3', ok: false, reason: 'background', tasks: ['shell running'] })
})

// the description of the watch Claude Code arms by itself on publish (register.ts ARTIFACT_WATCH), and every
// label 2.1.296 writes for an artifact watch (zjt)
const WATCH_URL = 'https://claude.ai/artifact/EXAMPLEARTIFACTID'
const WATCH_LABELS = [
  'auto-armed on publish',
  'attached via /artifacts',
  'watch requested',
  'resume requested',
  're-armed on session resume',
  'presence while editing via MCP',
  'watch requested; auto-replies since stopped',
]
const watchTask = (id: string, url = WATCH_URL, label = 'auto-armed on publish') => ({
  id,
  type: 'monitor',
  status: 'running',
  description: `live updates for artifact ${url} (${label})`,
})

test('exit: the auto-armed artifact watch alone is not work in flight; beside any other task the exit is refused', async ($, on) => {
  const w = world(on)
  await $.classic.Stop({ stop_hook_active: false, background_tasks: [watchTask('a1'), watchTask('a2')] })
  let reply = w.replied('w1')
  const exited = w.replied('cmd:exit')
  await $.session.receive(peer('[sala-mod] exit w1'))
  expect(await reply).toEqual({ reqid: 'w1', ok: true })
  await exited
  expect(w.commands.filter(c => c.command === 'exit').length).toBe(1)

  await $.classic.Stop({
    stop_hook_active: false,
    background_tasks: [watchTask('a1'), { id: 't1', type: 'shell', status: 'running', description: 'sleep', command: 'sleep 600' }],
  })
  reply = w.replied('w2')
  await $.session.receive(peer('[sala-mod] exit w2'))
  expect(await reply).toEqual({ reqid: 'w2', ok: false, reason: 'background', tasks: ['shell running'] })

  // an unknown label on a monitor, or a real label on another type: work in flight, as before
  await $.classic.Stop({
    stop_hook_active: false,
    background_tasks: [
      { id: 'm1', type: 'monitor', status: 'running', description: `live updates for artifact ${WATCH_URL} (watch started)` },
      { ...watchTask('m2', WATCH_URL, 'watch requested'), type: 'shell' },
    ],
  })
  reply = w.replied('w3')
  await $.session.receive(peer('[sala-mod] exit w3'))
  expect(await reply).toEqual({ reqid: 'w3', ok: false, reason: 'background', tasks: ['monitor running', 'shell running'] })
  expect(w.commands.filter(c => c.command === 'exit').length).toBe(1)
})

test('exit: every label the CLI writes for an artifact watch is not work in flight; a near miss is', async ($, on) => {
  const w = world(on)
  let n = 0
  // a watch requested by the session, and the auto-armed one as it comes back after a relaunch, among them
  for (const label of WATCH_LABELS) {
    await $.classic.Stop({ stop_hook_active: false, background_tasks: [watchTask('a1', WATCH_URL, label)] })
    const id = `l${++n}`
    const reply = w.replied(id)
    const exited = w.replied('cmd:exit')
    await $.session.receive(peer(`[sala-mod] exit ${id}`))
    expect(await reply).toEqual({ reqid: id, ok: true })
    await exited
  }
  expect(w.commands.filter(c => c.command === 'exit').length).toBe(WATCH_LABELS.length)

  // a requested watch beside a shell: the shell refuses the exit, the watch is not named
  await $.classic.Stop({
    stop_hook_active: false,
    background_tasks: [
      watchTask('a1', WATCH_URL, 'watch requested'),
      { id: 't1', type: 'shell', status: 'running', description: 'sleep', command: 'sleep 600' },
    ],
  })
  let reply = w.replied('s1')
  await $.session.receive(peer('[sala-mod] exit s1'))
  expect(await reply).toEqual({ reqid: 's1', ok: false, reason: 'background', tasks: ['shell running'] })

  // more words after the label, a cut-off label, another case, two labels: each one work in flight
  const near = [
    `live updates for artifact ${WATCH_URL} (watch requested) and a build`,
    `live updates for artifact ${WATCH_URL} (watch requested; auto-replies)`,
    `live updates for artifact ${WATCH_URL} (Watch requested)`,
    `live updates for artifact ${WATCH_URL} (watch requested)(resume requested)`,
  ]
  for (const [i, description] of near.entries()) {
    await $.classic.Stop({
      stop_hook_active: false,
      background_tasks: [{ id: 'm1', type: 'monitor', status: 'running', description }],
    })
    reply = w.replied(`x${i}`)
    await $.session.receive(peer(`[sala-mod] exit x${i}`))
    expect(await reply).toEqual({ reqid: `x${i}`, ok: false, reason: 'background', tasks: ['monitor running'] })
  }
  expect(w.commands.filter(c => c.command === 'exit').length).toBe(WATCH_LABELS.length)
})

test('rename: /rename run with the name, then ok', async ($, on) => {
  const w = world(on)
  const reply = w.replied('n1')
  await $.session.receive(peer('[sala-mod] rename n1 demo-main'))
  expect(await reply).toEqual({ reqid: 'n1', ok: true })
  expect(w.commands).toEqual([{ command: 'rename', args: 'demo-main' }])
})

test('reload: answered ok at once, /reload-plugins run with no argument over a draft, and ok written once it answers "Reloaded:"', async ($, on) => {
  const w = world(on)
  w.draft = 'unsent words'
  let give: (v: { text?: string }) => void = () => undefined
  const answer = new Promise<{ text?: string }>(resolve => {
    give = resolve
  })
  w.answer = () => answer
  const reply = w.replied('l1')
  const state = w.replied('reload-state')
  expect(await $.session.receive(peer('[sala-mod] reload l1'))).toEqual({ consumed: 'sala: reload request l1' })
  // the request is answered while the command is still waiting, and nothing is written for it yet
  expect(await reply).toEqual({ reqid: 'l1', ok: true })
  expect(w.files.has(`${DIR}/S1.reload.json`)).toBe(false)
  give({ text: 'Reloaded: 2 plugins · 3 skills' })
  expect(await state).toEqual({ begun: 1_700_000_000_000, ok: true, text: 'Reloaded: 2 plugins · 3 skills' })
  expect(w.files.has(`${DIR}/S1.reload.json`)).toBe(true)
  expect(w.commands).toEqual([{ command: 'reload-plugins', args: '' }])
  expect(w.draft).toBe('unsent words')
})

test('reload: an answer that is not "Reloaded:", and no answer text, are written as not ok', async ($, on) => {
  const w = world(on)
  const cases: [string, { text?: string }, string][] = [
    ['l2', { text: 'Plugins changed. Run /reload-plugins --force to apply.' }, 'Plugins changed. Run /reload-plugins --force to apply.'],
    ['l3', {}, ''],
  ]
  for (const [id, said, text] of cases) {
    w.answer = async () => said
    const state = w.replied('reload-state')
    await $.session.receive(peer(`[sala-mod] reload ${id}`))
    expect(await state).toEqual({ begun: 1_700_000_000_000, ok: false, text })
  }
  // --force is never added, whatever the answer asked for
  expect(w.commands).toEqual([
    { command: 'reload-plugins', args: '' },
    { command: 'reload-plugins', args: '' },
  ])
})

test('reload: a rejected command is answered ok to the request and written as not ok with why', async ($, on) => {
  const w = world(on)
  w.answer = async () => {
    throw new Error('the session was stopped and nobody has sent input since')
  }
  const reply = w.replied('l4')
  const state = w.replied('reload-state')
  await $.session.receive(peer('[sala-mod] reload l4'))
  expect(await reply).toEqual({ reqid: 'l4', ok: true })
  const got = await state
  expect(got).toMatchObject({ begun: 1_700_000_000_000, ok: false })
  // the test kit's engine words a hook's throw its own way; what is held here is that the rejection's words are kept
  expect(String(got.text).length).toBeGreaterThan(0)
})

test('reload: the mark of a running reload is there while the command runs and gone once it is answered', async ($, on) => {
  const w = world(on)
  let give: (v: { text?: string }) => void = () => undefined
  const answer = new Promise<{ text?: string }>(resolve => {
    give = resolve
  })
  w.answer = () => answer
  const reply = w.replied('l5')
  const state = w.replied('reload-state')
  const cleared = w.replied('mark-gone')
  await $.session.receive(peer('[sala-mod] reload l5'))
  await reply
  expect(w.files.get(`${DIR}/S1.reload.json.begun`)).toBe('{"begun":1700000000000}\n')
  give({ text: 'Reloaded: 1 plugin' })
  await state
  await cleared
  expect(w.files.has(`${DIR}/S1.reload.json.begun`)).toBe(false)
})

test('reload: a copy of the mod that the reload itself loaded writes the answer at its session start', async ($, on) => {
  const w = world(on)
  w.files.set(`${DIR}/S1.reload.json.begun`, '{"begun":1699999999000}\n')
  const state = w.replied('reload-state')
  const cleared = w.replied('mark-gone')
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  expect(await state).toEqual({ begun: 1_699_999_999_000, ok: true, text: 'Reloaded: the reload replaced the sala mod itself' })
  await cleared
  expect(w.files.has(`${DIR}/S1.reload.json.begun`)).toBe(false)
  expect(w.commands).toEqual([])
})

test('unmarked lines and other origins pass through; a malformed id is consumed', async ($, on) => {
  const w = world(on)
  on('session.receive', ($, e) => ({ text: e.text }))
  expect(await $.session.receive(peer('hello from a peer'))).toEqual({ text: 'hello from a peer' })
  expect(await $.session.receive({ origin: { kind: 'bridge' }, text: '[sala-mod] exit x1' })).toEqual({
    text: '[sala-mod] exit x1',
  })
  expect(await $.session.receive(peer('[sala-mod] exit ../../etc'))).toEqual({ consumed: 'sala: a malformed request' })
  expect(w.commands).toEqual([])
})

test('the presence stamp at session start', async ($, on) => {
  const w = world(on, 'S9')
  const stamped = w.replied('stamp')
  await $.session.start({ cwd: '/tmp', surface: 'terminal', isInteractive: true })
  expect(await stamped).toEqual({
    present: true,
    version: 1,
    sessionId: 'S9',
    at: 1_700_000_000_000,
  })
  expect(w.files.has(`${DIR}/S9.json`)).toBe(true)
})

const SAID = { role: 'user', text: 'a synthetic line', toolUses: [] } as never

// the marker sala-web reads for its "compacting" line: there while the engine's call runs, gone when it ends or throws
for (const [name, fails] of [['ends', false], ['fails', true]] as const) {
  test(`compaction: the marker is there while it runs and gone when it ${name}`, async ($, on) => {
    const w = world(on)
    const seen: (string | undefined)[] = []
    on('fs.remove', ($, e) => {
      w.files.delete(e.path)
      return { value: undefined }
    })
    on('session.compact', () => {
      seen.push(w.files.get(`${DIR}/S1.compacting.json`))
      if (fails) throw new Error('the summary request failed')
      return { messages: [SAID] }
    })
    await $.session.compact({ trigger: 'manual', messages: [SAID] }).catch(() => undefined)
    expect(seen).toEqual(['{"at":1700000000000}\n'])
    expect(w.files.has(`${DIR}/S1.compacting.json`)).toBe(false)
  })
}

test('compaction: a precompute and a subagent leave no marker', async ($, on) => {
  const w = world(on)
  const seen: boolean[] = []
  on('session.compact', () => {
    seen.push(w.files.has(`${DIR}/S1.compacting.json`))
    return { messages: [SAID] }
  })
  await $.session.compact({ trigger: 'precompute', messages: [SAID] })
  await $.session.compact({ trigger: 'auto', agentId: 'a1', messages: [SAID] })
  expect(seen).toEqual([false, false])
})
