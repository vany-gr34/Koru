# Mobile app (Expo / React Native)

Not started yet. It will use the same `/api` as the web app, and can reuse `web/src/api.ts` (types and calls) and
`web/src/time.ts`.

Before starting, the API needs a token login for phones: today it only accepts the browser cookie. On a real phone,
`localhost` is the phone itself, so the app must call the computer's address on the same Wi-Fi.
