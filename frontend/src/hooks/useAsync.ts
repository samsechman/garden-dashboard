import { useState, useEffect, useCallback, type DependencyList } from 'react'
import { ApiError } from '../api/client'

// useAsync(load, deps) — run an async loader and track its result.
//
// - Calls load() on mount and again whenever any value in `deps` changes
//   (compared with Object.is, like useEffect). `load` itself is not a
//   dependency: list everything it reads in `deps`, as you would for useEffect.
// - refetch() runs load() again with the current deps.
// - Only the most recent request may update state. Results from a superseded
//   request (deps changed or refetch() called) or from after unmount are
//   dropped, which also makes it safe under StrictMode's double-run effects.
// - `loading` is true from the first render until the first request settles,
//   and again while any later request is in flight. `data` keeps the last
//   successful value while reloading and after a failed reload.
// - `error` is a display string: an ApiError's own message, otherwise the
//   generic 'Failed to load.' (raw network/JS error text is never shown).
//   Callers that want fixed wording can ignore the text and check `error !== null`.
export interface AsyncState<T> {
  data: T | undefined
  loading: boolean
  error: string | null
  refetch: () => void
}

interface State<T> {
  data: T | undefined
  loading: boolean
  error: string | null
}

function sameDeps(a: DependencyList, b: DependencyList): boolean {
  return a.length === b.length && a.every((v, i) => Object.is(v, b[i]))
}

function errorMessage(e: unknown): string {
  return e instanceof ApiError ? e.message : 'Failed to load.'
}

export function useAsync<T>(load: () => Promise<T>, deps: DependencyList): AsyncState<T> {
  const [state, setState] = useState<State<T>>({ data: undefined, loading: true, error: null })
  const [attempt, setAttempt] = useState(0)
  const [prevDeps, setPrevDeps] = useState<DependencyList>(deps)

  // Deps changed since the last render: show loading for the new inputs right
  // away (adjusting state during render, rather than in the effect below).
  if (!sameDeps(prevDeps, deps)) {
    setPrevDeps(deps)
    setState(s => ({ ...s, loading: true, error: null }))
  }

  useEffect(() => {
    let cancelled = false
    load().then(
      data => {
        if (!cancelled) setState({ data, loading: false, error: null })
      },
      (e: unknown) => {
        if (!cancelled) setState(s => ({ data: s.data, loading: false, error: errorMessage(e) }))
      },
    )
    return () => {
      cancelled = true
    }
    // The caller's deps (plus the refetch counter) decide when to reload.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt])

  const refetch = useCallback(() => {
    setState(s => ({ ...s, loading: true, error: null }))
    setAttempt(a => a + 1)
  }, [])

  return { ...state, refetch }
}
