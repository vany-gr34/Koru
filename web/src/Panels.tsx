import { ArrowUp, Plus, Sparkles } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { api, type AgentReply, type Draft, type Event, type EventKind, type Habit, type HabitWindow, type Notice, type Profile, type Task } from './api'
import { addDays, duration, shortDay, WEEKDAYS } from './time'
import { Dialog, Field, Form, text, useAction } from './ui'

type Changed = { onChanged: () => Promise<void> }

// ---------- Plan ----------
export type Line = { from: 'me' | 'koru'; text: string }

const EXAMPLES = [
  'Exam next Friday, a report of about 5 hours, and gym 3 times a week',
  'Keep Sunday afternoon free for my family',
  "I'm not feeling well today",
]

export function PlanPanel({ draft, notices, today, log, setLog, onReply }: {
  draft: Draft | null; notices: Notice[]; today: string; log: Line[]
  setLog: (update: (log: Line[]) => Line[]) => void; onReply: (r: AgentReply) => Promise<void>
}) {
  const [message, setMessage] = useState('')
  const { busy, error, run } = useAction()
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'nearest' }) }, [log, draft, busy])

  const step = (action: () => Promise<AgentReply>, said?: string) => run(async () => {
    if (said) setLog((l) => [...l, { from: 'me', text: said }])
    try {
      const reply = await action()
      setLog((l) => [...l, { from: 'koru', text: reply.message }])
      await onReply(reply)
    } catch (e) {
      if (said) { setMessage(said); setLog((l) => l.slice(0, -1)) } // give their words back
      throw e
    }
  })
  const send = () => {
    const said = message.trim()
    if (!said || busy) return
    setMessage('')
    step(() => api.chat(said), said)
  }

  return (
    <section className="panel plan">
      <div className="conversation" aria-live="polite">
        {!draft && notices.map((n) => (
          <div key={n.kind} className={`notice ${n.kind}`}>
            <p>{n.text}</p>
            {n.kind !== 'overload' && <button className="secondary" disabled={busy} onClick={() => step(() => api.plan())}>Plan my time</button>}
          </div>
        ))}
        {log.length === 0 && !draft && (
          <div className="welcome">
            <h2>What's on your mind?</h2>
            <p>Write it the way you'd say it. Koru drafts a plan, and nothing changes until you approve it.</p>
            {EXAMPLES.map((e) => <button key={e} className="example" onClick={() => setMessage(e)}>{e}</button>)}
          </div>
        )}
        {log.map((l, i) => <p key={i} className={`line ${l.from}`}>{l.text}</p>)}
        {busy && <p className="line koru thinking">Working it out…</p>}
        {draft && !busy && (
          <div className="draft-card">
            <h2>Your draft</h2>
            {log.length === 0 && <p>{draft.message}</p>}
            {draft.summary.length > 0 && <ul>{draft.summary.map((s, i) => <li key={i}>{s}</li>)}</ul>}
            <DraftSessions draft={draft} />
            {draft.unfit.map((u) => (
              <div key={u.id} className="unfit">
                <span><b>{u.title}</b> {duration(u.minutes)} without a place{u.deadline && `, due ${shortDay(u.deadline)}`}</span>
                {u.kind === 'task' && u.deadline && (
                  <button className="secondary" onClick={() => step(() => api.plan({
                    postpone: { [u.id]: addDays(u.deadline! < today ? today : u.deadline!, 7) } }))}>Give it a week more</button>
                )}
              </div>
            ))}
            <footer>
              <button className="primary" onClick={() => step(() => api.answer(true))}>
                {draft.unfit.length ? 'Approve what fits' : 'Approve'}
              </button>
              <button className="quiet" onClick={() => step(() => api.answer(false))}>Not now</button>
            </footer>
          </div>
        )}
        {error && <p className="error" role="alert">{error}</p>}
        <div ref={end} />
      </div>
      <form className="composer" onSubmit={(e) => { e.preventDefault(); send() }}>
        <textarea id="message" rows={2} maxLength={4000} value={message} aria-label="Message to Koru"
          placeholder={draft ? 'Tell Koru what to change' : 'Exam Friday, gym 3 times…'}
          onChange={(e) => setMessage(e.target.value)}
          onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); send() } }} />
        <button className="primary icon" aria-label="Send" disabled={busy || !message.trim()}><ArrowUp /></button>
      </form>
    </section>
  )
}

function DraftSessions({ draft }: { draft: Draft }) {
  const fresh = draft.sessions.filter((s) => s.change !== 'kept')
  if (!fresh.length) return null
  return (
    <ol className="draft-sessions">
      {fresh.map((s) => <li key={s.id}><span>{shortDay(s.date)}</span><span>{s.start}</span><b>{s.title}</b></li>)}
    </ol>
  )
}

// ---------- Tasks ----------
const PRIORITY = { 5: 'Essential', 4: 'Important', 3: 'Normal', 2: 'Low', 1: 'Can wait' }

export function TasksPanel({ tasks, onChanged, onPlan }: { tasks: Task[]; onPlan: () => void } & Changed) {
  const [editing, setEditing] = useState<Task | 'new' | null>(null)
  const { busy, error, run } = useAction()
  const toggle = ({ id, title, minutes, deadline, priority, done }: Task) => run(async () => {
    await api.tasks.save({ title, minutes, deadline, priority, done: !done }, id)
    await onChanged()
  })
  const open = tasks.filter((t) => !t.done), done = tasks.filter((t) => t.done)
  const row = (t: Task) => (
    <li key={t.id} className={t.done ? 'finished' : ''}>
      <input type="checkbox" checked={t.done} disabled={busy} onChange={() => toggle(t)} aria-label={`${t.title} is finished`} />
      <button className="row" onClick={() => setEditing(t)}>
        <b>{t.title}</b>
        <span>{duration(t.minutes)}{t.deadline && `, due ${shortDay(t.deadline)}`}</span>
        {!t.done && (
          <span className="progress" aria-hidden="true">
            <i className="is-done" style={{ inlineSize: `${Math.min(100, (t.done_minutes / t.minutes) * 100)}%` }} />
            <i className="is-planned" style={{ inlineSize: `${Math.min(100, (t.planned_minutes / t.minutes) * 100)}%` }} />
          </span>
        )}
        {!t.done && <small>{[t.done_minutes && `${duration(t.done_minutes)} done`, t.planned_minutes && `${duration(t.planned_minutes)} planned`,
          t.unplanned_minutes && `${duration(t.unplanned_minutes)} without a time`].filter(Boolean).join(', ')}</small>}
      </button>
    </li>
  )
  return (
    <section className="panel">
      <header><h2>Tasks</h2><button className="secondary" onClick={() => setEditing('new')}><Plus /> Add task</button></header>
      {error && <p className="error" role="alert">{error}</p>}
      {!tasks.length && <p className="empty">Nothing here yet. Add a task, or tell Koru about your week.</p>}
      <ul className="items">{open.map(row)}</ul>
      {open.some((t) => t.unplanned_minutes > 0) &&
        <button className="primary wide" onClick={onPlan}><Sparkles /> Plan my time</button>}
      {done.length > 0 && <details><summary>{done.length} finished</summary><ul className="items">{done.map(row)}</ul></details>}
      {editing && <TaskDialog task={editing === 'new' ? undefined : editing} onClose={() => setEditing(null)} onChanged={onChanged} />}
    </section>
  )
}

function TaskDialog({ task, onClose, onChanged }: { task?: Task; onClose: () => void } & Changed) {
  const finish = async () => { await onChanged(); onClose() }
  return (
    <Dialog title={task ? 'Edit task' : 'New task'} onClose={onClose}>
      <Form submit="Save" onSubmit={async (d) => {
        await api.tasks.save({
          title: text(d, 'title'), minutes: Math.round(Number(d.get('hours')) * 60), deadline: text(d, 'deadline') || null,
          priority: Number(d.get('priority')), done: task?.done ?? false,
        }, task?.id)
        await finish()
      }} onDelete={task && (async () => { await api.tasks.remove(task.id); await finish() })}>
        <Field label="What needs doing?"><input name="title" required maxLength={200} defaultValue={task?.title} autoFocus /></Field>
        <div className="pair">
          <Field label="Hours in total"><input name="hours" type="number" min={0.25} max={100} step={0.25} required defaultValue={task ? task.minutes / 60 : 1} /></Field>
          <Field label="Due"><input name="deadline" type="date" defaultValue={task?.deadline ?? ''} /></Field>
        </div>
        <Field label="Importance">
          <select name="priority" defaultValue={task?.priority ?? 3}>
            {Object.entries(PRIORITY).sort((a, b) => Number(b[0]) - Number(a[0])).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
          </select>
        </Field>
      </Form>
    </Dialog>
  )
}

// ---------- Routines ----------
const WINDOW: Record<HabitWindow, string> = { any: 'Any time', morning: 'Morning', afternoon: 'Afternoon', evening: 'Evening' }
const when = (e: Event) => (e.date ? shortDay(e.date) : e.weekdays.length === 7 ? 'Every day' : e.weekdays.map((d) => WEEKDAYS[d]).join(', '))

export function RoutinesPanel({ events, habits, today, onChanged }: { events: Event[]; habits: Habit[]; today: string } & Changed) {
  const [event, setEvent] = useState<Event | EventKind | null>(null)
  const [habit, setHabit] = useState<Habit | 'new' | null>(null)
  const current = events.filter((e) => !e.date || e.date >= today)
  const list = (kind: EventKind) => (
    <ul className="items">
      {current.filter((e) => e.kind === kind).map((e) => (
        <li key={e.id}><button className={`row swatch ${kind}`} onClick={() => setEvent(e)}><b>{e.title}</b><span>{when(e)}, {e.start}–{e.end}</span></button></li>
      ))}
    </ul>
  )
  return (
    <section className="panel">
      <header><h2>Protected time</h2><button className="secondary" onClick={() => setEvent('rest')}><Plus /> Add</button></header>
      <p className="hint">Meals, family, rest. Koru never plans work here.</p>
      {list('rest')}
      <header><h2>Habits</h2><button className="secondary" onClick={() => setHabit('new')}><Plus /> Add</button></header>
      <p className="hint">Things you want room for each week, without a fixed time.</p>
      <ul className="items">
        {habits.map((h) => (
          <li key={h.id}><button className="row swatch habit" onClick={() => setHabit(h)}><b>{h.title}</b><span>{h.per_week}× a week, {duration(h.minutes)}{h.window !== 'any' && `, ${WINDOW[h.window].toLowerCase()}`}</span></button></li>
        ))}
      </ul>
      <header><h2>Commitments</h2><button className="secondary" onClick={() => setEvent('commitment')}><Plus /> Add</button></header>
      <p className="hint">Classes, work, appointments. These count towards your daily limit.</p>
      {list('commitment')}
      {event && <EventDialog event={typeof event === 'string' ? undefined : event} kind={typeof event === 'string' ? event : event.kind}
        today={today} onClose={() => setEvent(null)} onChanged={onChanged} />}
      {habit && <HabitDialog habit={habit === 'new' ? undefined : habit} onClose={() => setHabit(null)} onChanged={onChanged} />}
    </section>
  )
}

export function EventDialog({ event, kind, today, onClose, onChanged }: {
  event?: Event; kind: EventKind; today: string; onClose: () => void
} & Changed) {
  const [weekly, setWeekly] = useState(!event?.date)
  const finish = async () => { await onChanged(); onClose() }
  return (
    <Dialog title={event ? event.title : kind === 'rest' ? 'Protect some time' : 'New commitment'} onClose={onClose}>
      <Form submit="Save" onSubmit={async (d) => {
        await api.events.save({
          title: text(d, 'title'), kind: text(d, 'kind') as EventKind, start: text(d, 'start'), end: text(d, 'end'),
          date: weekly ? null : text(d, 'date'), weekdays: weekly ? d.getAll('weekday').map(Number) : [],
        }, event?.id)
        await finish()
      }} onDelete={event && (async () => { await api.events.remove(event.id); await finish() })}>
        <Field label="Name"><input name="title" required maxLength={200} defaultValue={event?.title} autoFocus={!event} /></Field>
        <Field label="Type">
          <select name="kind" defaultValue={kind}><option value="rest">Protected time</option><option value="commitment">Commitment</option></select>
        </Field>
        <div className="switch" role="group" aria-label="How often">
          <button type="button" aria-pressed={weekly} onClick={() => setWeekly(true)}>Every week</button>
          <button type="button" aria-pressed={!weekly} onClick={() => setWeekly(false)}>Just once</button>
        </div>
        {weekly ? (
          <div className="weekdays" role="group" aria-label="Days">
            {WEEKDAYS.map((d, i) => (
              <label key={d}><input type="checkbox" name="weekday" value={i} defaultChecked={event?.weekdays.includes(i)} /><span>{d}</span></label>
            ))}
          </div>
        ) : <Field label="Date"><input name="date" type="date" required defaultValue={event?.date ?? today} /></Field>}
        <div className="pair">
          <Field label="From"><input name="start" type="time" required defaultValue={event?.start ?? '09:00'} /></Field>
          <Field label="To"><input name="end" type="time" required defaultValue={event?.end ?? '10:00'} /></Field>
        </div>
      </Form>
    </Dialog>
  )
}

function HabitDialog({ habit, onClose, onChanged }: { habit?: Habit; onClose: () => void } & Changed) {
  const finish = async () => { await onChanged(); onClose() }
  return (
    <Dialog title={habit ? 'Edit habit' : 'New habit'} onClose={onClose}>
      <Form submit="Save" onSubmit={async (d) => {
        await api.habits.save({
          title: text(d, 'title'), minutes: Number(d.get('minutes')), per_week: Number(d.get('per_week')),
          window: text(d, 'window') as HabitWindow,
        }, habit?.id)
        await finish()
      }} onDelete={habit && (async () => { await api.habits.remove(habit.id); await finish() })}>
        <Field label="Name"><input name="title" required maxLength={200} defaultValue={habit?.title} autoFocus={!habit} /></Field>
        <div className="pair">
          <Field label="Times a week"><input name="per_week" type="number" min={1} max={7} required defaultValue={habit?.per_week ?? 3} /></Field>
          <Field label="Minutes each time"><input name="minutes" type="number" min={15} max={240} step={15} required defaultValue={habit?.minutes ?? 60} /></Field>
        </div>
        <Field label="Best time of day">
          <select name="window" defaultValue={habit?.window ?? 'any'}>{Object.entries(WINDOW).map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
        </Field>
      </Form>
    </Dialog>
  )
}

// ---------- Settings ----------
export function SettingsPanel({ me, onSaved, onOut, onChanged }: { me: Profile; onSaved: (me: Profile) => void; onOut: () => void } & Changed) {
  const [saved, setSaved] = useState(false)
  const [leaving, setLeaving] = useState(false)
  const { error, run } = useAction()
  const zones = Intl.supportedValuesOf('timeZone')
  return (
    <section className="panel">
      <header><h2>Your days</h2></header>
      <Form submit="Save" onSubmit={async (d) => {
        setSaved(false)
        onSaved(await api.saveMe({
          email: me.email, name: text(d, 'name'), timezone: text(d, 'timezone'), day_start: text(d, 'day_start'), day_end: text(d, 'day_end'),
          max_day_minutes: Math.round(Number(d.get('max')) * 60), focus_minutes: Number(d.get('focus')), break_minutes: Number(d.get('break')),
        }))
        await onChanged()
        setSaved(true)
      }}>
        <div className="pair">
          <Field label="Plan from"><input name="day_start" type="time" required defaultValue={me.day_start} /></Field>
          <Field label="Until"><input name="day_end" type="time" required defaultValue={me.day_end === '24:00' ? '23:45' : me.day_end} /></Field>
        </div>
        <Field label="Most hours in a day" hint="Work and commitments together"><input name="max" type="number" min={0.5} max={16} step={0.5} required defaultValue={me.max_day_minutes / 60} /></Field>
        <div className="pair">
          <Field label="Longest session, minutes"><input name="focus" type="number" min={15} max={240} step={15} required defaultValue={me.focus_minutes} /></Field>
          <Field label="Break after, minutes"><input name="break" type="number" min={0} max={120} step={5} required defaultValue={me.break_minutes} /></Field>
        </div>
        <Field label="Name"><input name="name" required maxLength={80} defaultValue={me.name} /></Field>
        <Field label="Timezone">
          <select name="timezone" defaultValue={me.timezone}>{[...new Set([me.timezone, ...zones])].map((z) => <option key={z}>{z}</option>)}</select>
        </Field>
        {saved && <p className="saved" role="status">Saved. New plans will use this.</p>}
      </Form>
      <header><h2>Account</h2></header>
      <p className="hint">{me.email}</p>
      {error && <p className="error" role="alert">{error}</p>}
      <div className="stack">
        <button className="secondary" onClick={() => run(async () => { await api.logout(); onOut() })}>Log out</button>
        <button className="quiet" onClick={() => setLeaving(true)}>Delete my account</button>
      </div>
      {leaving && (
        <Dialog title="Delete your account" onClose={() => setLeaving(false)}>
          <p>This removes your calendar, tasks, habits and conversation for good.</p>
          <Form submit="Delete everything" onSubmit={async (d) => { await api.deleteMe({ email: me.email, password: text(d, 'password') }); onOut() }}>
            <Field label="Your password"><input name="password" type="password" required autoComplete="current-password" /></Field>
          </Form>
        </Dialog>
      )}
    </section>
  )
}
