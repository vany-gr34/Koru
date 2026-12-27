import { Check } from 'lucide-react'
import type { Calendar, DayLoad, Draft, Occurrence, Profile, Session } from './api'
import { addDays, duration, format, length, minutes, mondayOf, shortDay, WEEKDAYS } from './time'

export type Item = {
  id: string; title: string; date: string; start: string; end: string
  look: 'task' | 'habit' | 'commitment' | 'rest'
  draft?: 'new' | 'moved'; session?: Session; event?: Occurrence
}

/** What to show: the calendar itself, or the calendar as it would be if the draft were approved. */
export function toItems(calendar: Calendar, draft: Draft | null): Item[] {
  const look = (s: { task_id: string | null }) => (s.task_id ? 'task' : 'habit') as Item['look']
  const inDraft = new Set(draft?.sessions.map((s) => s.id))
  const gone = new Set(draft?.dropped)
  const items: Item[] = [
    ...calendar.events.map((e) => ({ ...e, look: e.kind, event: e })),
    ...calendar.sessions.filter((s) => !inDraft.has(s.id) && !gone.has(s.id)).map((s) => ({ ...s, look: look(s), session: s })),
  ]
  if (draft) {
    const saved = new Map(calendar.sessions.map((s) => [s.id, s]))
    const days = new Set(calendar.days.map((d) => d.date))
    items.push(
      ...draft.events.filter((e) => days.has(e.date)).map((e) => ({ ...e, look: e.kind, draft: 'new' as const })),
      ...draft.sessions.filter((s) => days.has(s.date)).map((s) => ({
        ...s, look: look(s), draft: s.change === 'kept' ? undefined : s.change,
        session: s.change === 'kept' ? saved.get(s.id) : undefined,
      })),
    )
  }
  return items.sort((a, b) => a.date.localeCompare(b.date) || a.start.localeCompare(b.start))
}

/** Put overlapping items side by side. */
function lanes(items: Item[]): { item: Item; lane: number; of: number }[] {
  const out: { item: Item; lane: number; of: number }[] = []
  let group: typeof out = [], until = 0
  const close = () => { const of = Math.max(0, ...group.map((g) => g.lane)) + 1; group.forEach((g) => { g.of = of }); group = [] }
  for (const item of items) {
    if (minutes(item.start) >= until) close()
    const busy = new Set(group.filter((g) => g.item.end > item.start).map((g) => g.lane))
    let lane = 0
    while (busy.has(lane)) lane++
    const entry = { item, lane, of: 1 }
    group.push(entry)
    out.push(entry)
    until = Math.max(until, minutes(item.end))
  }
  close()
  return out
}

const HOUR = 52
const LEVEL = { open: 'Open', light: 'Light day', full: 'Full day', over: 'Past your limit' }

function Load({ day }: { day: DayLoad }) {
  const total = day.planned_minutes + day.commitment_minutes
  return (
    <span className={`load ${day.level}`} title={`${LEVEL[day.level]}: ${duration(total)} of ${duration(day.limit_minutes)}`}>
      <i style={{ inlineSize: `${Math.min(100, (total / day.limit_minutes) * 100)}%` }} />
    </span>
  )
}

export function DaysView({ calendar, items, me, onPick }: {
  calendar: Calendar; items: Item[]; me: Profile; onPick: (item: Item) => void
}) {
  const today = calendar.now.slice(0, 10), nowMinutes = minutes(calendar.now.slice(11, 16))
  const first = Math.floor(Math.min(minutes(me.day_start), ...items.map((i) => minutes(i.start))) / 60)
  const last = Math.ceil(Math.max(minutes(me.day_end), ...items.map((i) => minutes(i.end))) / 60)
  const hours = Array.from({ length: last - first }, (_, i) => first + i)
  const top = (m: number) => ((m - first * 60) / 60) * HOUR
  return (
    <div className="grid-scroll">
      <div className="grid" style={{ '--days': calendar.days.length, '--hour': `${HOUR}px` } as React.CSSProperties}>
        <div className="corner" />
        {calendar.days.map((d) => (
          <div key={d.date} className={`day-head${d.date === today ? ' today' : ''}`}>
            <span>{format(d.date, { weekday: 'short' })} <b>{format(d.date, { day: 'numeric' })}</b></span>
            <Load day={d} />
          </div>
        ))}
        <div className="hours" style={{ blockSize: hours.length * HOUR }}>
          {hours.map((h) => <span key={h} style={{ insetBlockStart: top(h * 60) }}>{String(h).padStart(2, '0')}:00</span>)}
        </div>
        {calendar.days.map((d) => (
          <div key={d.date} className="column" style={{ blockSize: hours.length * HOUR }}>
            {lanes(items.filter((i) => i.date === d.date)).map(({ item, lane, of }) => {
              const size = length(item)
              return (
                <button key={item.id + item.start} onClick={() => onPick(item)}
                  disabled={!!item.draft}
                  className={`block ${item.look}${item.draft ? ' draft' : ''}${item.session?.done ? ' done' : ''}${item.session?.missed ? ' missed' : ''}${size < 45 ? ' short' : ''}`}
                  style={{
                    insetBlockStart: top(minutes(item.start)) + 1, blockSize: Math.max(20, (size / 60) * HOUR - 2),
                    insetInlineStart: `${(lane / of) * 100}%`, inlineSize: `calc(${100 / of}% - 3px)`,
                  }}
                  aria-label={`${item.title}, ${shortDay(item.date)}, ${item.start} to ${item.end}${item.draft ? ', draft' : ''}${item.session?.done ? ', done' : ''}`}>
                  <b>{item.session?.done && <Check />}{item.title}</b>
                  <span>{item.start}–{item.end}</span>
                </button>
              )
            })}
            {d.date === today && nowMinutes >= first * 60 && nowMinutes <= last * 60 &&
              <div className="now" style={{ insetBlockStart: top(nowMinutes) }} />}
          </div>
        ))}
      </div>
    </div>
  )
}

export function MonthView({ calendar, items, month, onDay }: {
  calendar: Calendar; items: Item[]; month: string; onDay: (day: string) => void
}) {
  const today = calendar.now.slice(0, 10)
  return (
    <div className="month">
      {WEEKDAYS.map((d) => <div key={d} className="month-head">{d}</div>)}
      {calendar.days.map((d) => {
        const mine = items.filter((i) => i.date === d.date && i.look !== 'rest')
        return (
          <button key={d.date} onClick={() => onDay(d.date)}
            className={`${d.date.slice(0, 7) !== month.slice(0, 7) ? 'outside ' : ''}${d.date === today ? 'today' : ''}`}
            aria-label={`${shortDay(d.date)}, ${LEVEL[d.level]}, ${mine.length} planned`}>
            <b>{format(d.date, { day: 'numeric' })}</b>
            {mine.slice(0, 3).map((i) => <span key={i.id + i.start} className={`dot ${i.look}${i.draft ? ' draft' : ''}`}>{i.title}</span>)}
            {mine.length > 3 && <small>{mine.length - 3} more</small>}
            <Load day={d} />
          </button>
        )
      })}
    </div>
  )
}

export const monthStart = (day: string) => mondayOf(addDays(day, 1 - Number(day.slice(8))))
