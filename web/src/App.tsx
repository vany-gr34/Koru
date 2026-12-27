import { CalendarDays, ChevronLeft, ChevronRight, ListChecks, MessageCircle, Repeat, Settings } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, type AgentReply, type Calendar, type Draft, type Event, type Habit, type Profile, type Session, type Task } from './api'
import { Auth } from './Auth'
import { DaysView, MonthView, monthStart, toItems, type Item } from './Calendar'
import { EventDialog, PlanPanel, RoutinesPanel, SettingsPanel, TasksPanel, type Line } from './Panels'
import { addDays, addMonths, format, length, mondayOf, shortDay } from './time'
import { Dialog, Field, Form, Koru } from './ui'

type View = 'day' | 'week' | 'month'
type Tab = 'calendar' | 'plan' | 'tasks' | 'routines' | 'settings'
const TABS = [
  ['calendar', 'Calendar', CalendarDays], ['plan', 'Plan', MessageCircle], ['tasks', 'Tasks', ListChecks],
  ['routines', 'Routines', Repeat], ['settings', 'Settings', Settings],
] as const

export function App() {
  const [me, setMe] = useState<Profile | null | undefined>()
  const [error, setError] = useState('')
  const check = useCallback(() => {
    setError('')
    api.me().then(setMe, (e) => (e instanceof ApiError && e.status === 401 ? setMe(null) : setError(e.message)))
  }, [])
  useEffect(check, [check])
  if (error) return <main className="loading"><p>{error}</p><button className="primary" onClick={check}>Try again</button></main>
  if (me === undefined) return <main className="loading"><Koru size={56} /></main>
  if (me === null) return <Auth onIn={setMe} />
  return <Home key={me.email} me={me} setMe={setMe} />
}

const todayIn = (timezone: string) => new Intl.DateTimeFormat('en-CA', { timeZone: timezone }).format(new Date())

function Home({ me, setMe }: { me: Profile; setMe: (me: Profile | null) => void }) {
  const today = todayIn(me.timezone)
  const [view, setView] = useState<View>(() => (matchMedia('(max-width: 700px)').matches ? 'day' : 'week'))
  const [day, setDay] = useState(today)
  const [tab, setTab] = useState<Tab>('plan')
  const [calendar, setCalendar] = useState<Calendar>()
  const [data, setData] = useState<{ tasks: Task[]; events: Event[]; habits: Habit[] }>({ tasks: [], events: [], habits: [] })
  const [draft, setDraft] = useState<Draft | null>(null)
  const [log, setLog] = useState<Line[]>([])
  const [picked, setPicked] = useState<Item | null>(null)
  const [error, setError] = useState('')

  const start = view === 'day' ? day : view === 'week' ? mondayOf(day) : monthStart(day)
  const days = { day: 1, week: 7, month: 42 }[view]

  const latest = useRef(0)
  const refresh = useCallback(async () => {
    const turn = ++latest.current
    try {
      const [c, tasks, events, habits] = await Promise.all([api.calendar(start, days), api.tasks.list(), api.events.list(), api.habits.list()])
      if (turn !== latest.current) return // a newer request is on its way
      setCalendar(c)
      setData({ tasks, events, habits })
      setError('')
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) setMe(null)
      else if (turn === latest.current) setError((e as Error).message)
    }
  }, [start, days, setMe])

  useEffect(() => { refresh() }, [refresh])
  useEffect(() => { api.draft().then((r) => setDraft(r.draft), () => {}) }, [])
  useEffect(() => { // keep the "now" line and missed sessions current
    const timer = setInterval(refresh, 5 * 60_000)
    addEventListener('focus', refresh)
    return () => { clearInterval(timer); removeEventListener('focus', refresh) }
  }, [refresh])

  const onReply = async (r: AgentReply) => {
    setDraft(r.draft)
    const first = r.draft?.sessions.find((s) => s.change !== 'kept')
    if (first && view !== 'month' && (first.date < start || first.date > addDays(start, days - 1))) setDay(first.date)
    else await refresh()
  }
  const go = (n: number) => setDay(view === 'month' ? addMonths(day, n) : addDays(day, n * days))
  const title = view === 'day' ? format(day, { weekday: 'long', day: 'numeric', month: 'long' })
    : view === 'month' ? format(day, { month: 'long', year: 'numeric' })
      : `${format(start, { day: 'numeric', month: 'short' })} – ${format(addDays(start, 6), { day: 'numeric', month: 'short', year: 'numeric' })}`
  const items = calendar ? toItems(calendar, draft) : []
  const event = picked?.event && data.events.find((e) => e.id === picked.event!.id)

  return (
    <div className="app" data-tab={tab}>
      <header className="top">
        <div className="wordmark"><Koru /> Koru</div>
        <div className="dates">
          <button className="icon" aria-label="Earlier" onClick={() => go(-1)}><ChevronLeft /></button>
          <button className="icon" aria-label="Later" onClick={() => go(1)}><ChevronRight /></button>
          <h1>{title}</h1>
          <button className="today-button" onClick={() => setDay(today)}>Today</button>
        </div>
        <div className="switch" role="group" aria-label="View">
          {(['day', 'week', 'month'] as const).map((v) => (
            <button key={v} aria-pressed={view === v} onClick={() => setView(v)}>{v[0].toUpperCase() + v.slice(1)}</button>
          ))}
        </div>
      </header>

      <main className="calendar">
        {error && <p className="error bar" role="alert">{error} <button className="link" onClick={refresh}>Try again</button></p>}
        {draft && <p className="draft-bar">You're looking at a draft. <button className="link" onClick={() => setTab('plan')}>Review it</button></p>}
        {calendar && (view === 'month'
          ? <MonthView calendar={calendar} items={items} month={day} onDay={(d) => { setDay(d); setView('day') }} />
          : <DaysView calendar={calendar} items={items} me={me} onPick={setPicked} />)}
      </main>

      <aside>
        <nav aria-label="Sections">
          {TABS.map(([id, label, Icon]) => (
            <button key={id} className={id} aria-current={tab === id ? 'page' : undefined} onClick={() => setTab(id)}><Icon /><span>{label}</span></button>
          ))}
        </nav>
        {(tab === 'plan' || tab === 'calendar') &&
          <PlanPanel draft={draft} notices={calendar?.notices ?? []} today={today} log={log} setLog={setLog} onReply={onReply} />}
        {tab === 'tasks' && <TasksPanel tasks={data.tasks} onChanged={refresh} onPlan={async () => {
          setTab('plan')
          try {
            const reply = await api.plan()
            setLog((l) => [...l, { from: 'koru', text: reply.message }])
            await onReply(reply)
          } catch (e) { setError((e as Error).message) }
        }} />}
        {tab === 'routines' && <RoutinesPanel events={data.events} habits={data.habits} today={today} onChanged={refresh} />}
        {tab === 'settings' && <SettingsPanel me={me} onSaved={setMe} onOut={() => setMe(null)} onChanged={refresh} />}
      </aside>

      {picked?.session && <SessionDialog session={picked.session} onClose={() => setPicked(null)} onChanged={refresh} />}
      {event && <EventDialog key={event.id} event={event} kind={event.kind} today={today} onClose={() => setPicked(null)} onChanged={refresh} />}
    </div>
  )
}

function SessionDialog({ session, onClose, onChanged }: { session: Session; onClose: () => void; onChanged: () => Promise<void> }) {
  const mark = async (done: boolean, actual: number | null) => {
    await api.mark(session.id, done, actual)
    await onChanged()
    onClose()
  }
  return (
    <Dialog title={session.title} onClose={onClose}>
      <p>{shortDay(session.date)}, {session.start}–{session.end}</p>
      {session.missed && <p className="hint">Did it happen? If not, that's okay. Koru can find it a new time.</p>}
      {session.done
        ? <Form submit="Mark as not done" onSubmit={() => mark(false, null)}>
            <p>Done{session.actual_minutes ? `, it took ${session.actual_minutes} minutes` : ''}. Well done.</p>
          </Form>
        : <Form submit="I did this" onSubmit={(d) => mark(true, Number(d.get('actual')) || null)}>
            <Field label="How many minutes did it take?"><input name="actual" type="number" min={1} max={1440} defaultValue={length(session)} /></Field>
          </Form>}
    </Dialog>
  )
}
