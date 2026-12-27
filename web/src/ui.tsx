import { X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'

export const Koru = ({ size = 28 }: { size?: number }) => (
  <svg width={size} height={size} viewBox="8 6 48 56" aria-hidden="true" className="koru">
    <path d="M14 58V30a18 18 0 0 1 36 0a13 13 0 0 1-26 0a9 9 0 0 1 18 0a5 5 0 0 1-9 2"
      fill="none" stroke="currentColor" strokeWidth="5" strokeLinecap="round" />
  </svg>
)

export function Dialog({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => { ref.current?.showModal() }, [])
  return (
    <dialog ref={ref} aria-label={title} onClose={onClose}
      onPointerDown={(e) => { if (e.target === ref.current) ref.current?.close() }}>
      <div className="dialog">
        <header>
          <h2>{title}</h2>
          <button type="button" className="icon" aria-label="Close" onClick={() => ref.current?.close()}><X /></button>
        </header>
        {children}
      </div>
    </dialog>
  )
}

/** Runs one action at a time and keeps its error message. */
export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = async (action: () => Promise<unknown>) => {
    if (busy) return
    setBusy(true)
    setError('')
    try { await action() } catch (e) { setError(e instanceof Error ? e.message : String(e)) } finally { setBusy(false) }
  }
  return { busy, error, run }
}

export function Form({ onSubmit, submit, onDelete, children }: {
  onSubmit: (data: FormData) => Promise<unknown>; submit: string; onDelete?: () => Promise<unknown>; children: ReactNode
}) {
  const { busy, error, run } = useAction()
  const send = (e: FormEvent<HTMLFormElement>) => {
    e.preventDefault()
    const data = new FormData(e.currentTarget)
    run(() => onSubmit(data))
  }
  return (
    <form onSubmit={send}>
      {children}
      {error && <p className="error" role="alert">{error}</p>}
      <footer>
        <button className="primary" disabled={busy}>{submit}</button>
        {onDelete && <button type="button" className="quiet" disabled={busy} onClick={() => run(onDelete)}>Delete</button>}
      </footer>
    </form>
  )
}

export const Field = ({ label, hint, children }: { label: string; hint?: string; children: ReactNode }) => (
  <label className="field"><span>{label}</span>{children}{hint && <small>{hint}</small>}</label>
)

export const text = (data: FormData, name: string) => String(data.get(name) ?? '')
