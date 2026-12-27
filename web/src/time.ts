// Days are ISO strings (2026-11-25) in the person's own timezone, so no conversion ever shifts them.

export const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']

const utc = (day: string) => new Date(`${day}T00:00:00Z`)

export function addDays(day: string, n: number): string {
  const d = utc(day)
  d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}

export function addMonths(day: string, n: number): string {
  const d = utc(day.slice(0, 8) + '01')
  d.setUTCMonth(d.getUTCMonth() + n)
  return d.toISOString().slice(0, 10)
}

export const mondayOf = (day: string) => addDays(day, -((utc(day).getUTCDay() + 6) % 7))

export const format = (day: string, options: Intl.DateTimeFormatOptions) =>
  new Intl.DateTimeFormat('en-GB', { ...options, timeZone: 'UTC' }).format(utc(day))

export const shortDay = (day: string) => format(day, { weekday: 'short', day: 'numeric', month: 'short' })

export const minutes = (time: string) => Number(time.slice(0, 2)) * 60 + Number(time.slice(3))

export const length = (b: { start: string; end: string }) => minutes(b.end) - minutes(b.start)

export function duration(total: number): string {
  const h = Math.floor(total / 60), m = total % 60
  return [h && `${h} h`, m && `${m} min`].filter(Boolean).join(' ') || '0 h'
}
