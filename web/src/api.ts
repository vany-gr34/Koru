// Types and calls for the Koru API. No browser-only code beyond fetch, so the mobile app can reuse it.

export type Profile = {
  email: string; name: string; timezone: string; day_start: string; day_end: string
  max_day_minutes: number; focus_minutes: number; break_minutes: number
}
export type TaskIn = { title: string; minutes: number; deadline: string | null; priority: number; done: boolean }
export type Task = TaskIn & { id: string; done_minutes: number; planned_minutes: number; unplanned_minutes: number }
export type EventKind = 'commitment' | 'rest'
export type EventIn = { title: string; kind: EventKind; date: string | null; weekdays: number[]; start: string; end: string }
export type Event = EventIn & { id: string }
export type HabitWindow = 'any' | 'morning' | 'afternoon' | 'evening'
export type HabitIn = { title: string; minutes: number; per_week: number; window: HabitWindow }
export type Habit = HabitIn & { id: string }
type Placed = { id: string; title: string; date: string; start: string; end: string }
export type Session = Placed & {
  task_id: string | null; habit_id: string | null; done: boolean; actual_minutes: number | null; missed: boolean
}
export type Occurrence = Placed & { kind: EventKind }
export type DayLoad = {
  date: string; planned_minutes: number; commitment_minutes: number; limit_minutes: number
  level: 'open' | 'light' | 'full' | 'over'
}
export type Notice = { kind: 'unplanned' | 'overload' | 'slipped'; text: string }
export type Calendar = { now: string; sessions: Session[]; events: Occurrence[]; days: DayLoad[]; notices: Notice[] }
export type DraftSession = Placed & { task_id: string | null; habit_id: string | null; change: 'kept' | 'moved' | 'new' }
export type Unfit = { id: string; title: string; kind: 'task' | 'habit'; minutes: number; deadline: string | null }
export type Draft = {
  message: string; summary: string[]; sessions: DraftSession[]; events: Occurrence[]; dropped: string[]; unfit: Unfit[]
}
export type AgentReply = { message: string; draft: Draft | null; failed: boolean }

export class ApiError extends Error {
  constructor(message: string, readonly status: number) { super(message) }
}

function describe(detail: unknown): string {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail) && detail[0]?.msg) {
    const { msg, loc } = detail[0] as { msg: string; loc: unknown[] }
    if (msg.startsWith('Value error, ')) return msg.slice(13)
    return `${String(loc.at(-1) ?? '').replaceAll('_', ' ')}: ${msg}`
  }
  return 'Something went wrong. Please try again.'
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined ? undefined : { 'content-type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
    })
  } catch {
    throw new ApiError("Koru can't be reached. Check your connection and try again.", 0)
  }
  if (response.status === 204) return undefined as T
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(describe(data?.detail), response.status)
  return data as T
}

const crud = <In, Out>(name: string) => ({
  list: () => call<Out[]>('GET', `/${name}`),
  save: (body: In, id?: string) => call<Out>(id ? 'PUT' : 'POST', id ? `/${name}/${id}` : `/${name}`, body),
  remove: (id: string) => call<void>('DELETE', `/${name}/${id}`),
})

export const api = {
  me: () => call<Profile>('GET', '/me'),
  signup: (b: { name: string; email: string; password: string; timezone: string }) => call<Profile>('POST', '/signup', b),
  login: (b: { email: string; password: string }) => call<Profile>('POST', '/login', b),
  logout: () => call<void>('POST', '/logout'),
  saveMe: ({ email: _, ...body }: Profile) => call<Profile>('PUT', '/me', body),
  deleteMe: (b: { email: string; password: string }) => call<void>('POST', '/me/delete', b),
  tasks: crud<TaskIn, Task>('tasks'),
  events: crud<EventIn, Event>('events'),
  habits: crud<HabitIn, Habit>('habits'),
  calendar: (start: string, days: number) => call<Calendar>('GET', `/calendar?start=${start}&days=${days}`),
  mark: (id: string, done: boolean, actual_minutes: number | null) =>
    call<Session>('PATCH', `/sessions/${id}`, { done, actual_minutes }),
  draft: () => call<AgentReply>('GET', '/draft'),
  chat: (message: string) => call<AgentReply>('POST', '/chat', { message }),
  plan: (b: { reshuffle?: boolean; postpone?: Record<string, string> } = {}) => call<AgentReply>('POST', '/plan', b),
  answer: (approve: boolean) => call<AgentReply>('POST', '/draft/answer', { approve }),
}
