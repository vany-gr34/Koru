import { useState } from 'react'
import { api, type Profile } from './api'
import { Field, Form, Koru, text } from './ui'

export function Auth({ onIn }: { onIn: (me: Profile) => void }) {
  const [joining, setJoining] = useState(true)
  const submit = async (data: FormData) => {
    const who = { email: text(data, 'email'), password: text(data, 'password') }
    onIn(joining
      ? await api.signup({ ...who, name: text(data, 'name'), timezone: Intl.DateTimeFormat().resolvedOptions().timeZone })
      : await api.login(who))
  }
  return (
    <main className="auth">
      <section className="auth-art">
        <div className="wordmark"><Koru /> Koru</div>
        <h1>Plan your week around your life</h1>
        <p>Koru protects your rest first, then finds a realistic place for everything else.</p>
        <Koru size={520} />
      </section>
      <section className="auth-form">
        <h2>{joining ? 'Create your account' : 'Welcome back'}</h2>
        <Form key={String(joining)} onSubmit={submit} submit={joining ? 'Create account' : 'Log in'}>
          {joining && <Field label="Your name"><input name="name" required maxLength={80} autoComplete="given-name" /></Field>}
          <Field label="Email"><input name="email" type="email" required autoComplete="email" /></Field>
          <Field label="Password" hint={joining ? 'At least 10 characters' : undefined}>
            <input name="password" type="password" required minLength={joining ? 10 : undefined}
              autoComplete={joining ? 'new-password' : 'current-password'} />
          </Field>
        </Form>
        <button className="link" onClick={() => setJoining(!joining)}>
          {joining ? 'I already have an account' : 'Create a new account'}
        </button>
      </section>
    </main>
  )
}
