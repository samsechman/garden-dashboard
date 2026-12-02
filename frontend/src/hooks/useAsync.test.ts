import { describe, it, expect, vi, afterEach } from 'vitest'
import { renderHook, act, waitFor } from '@testing-library/react'
import { useAsync } from './useAsync'
import { ApiError } from '../api/client'

// A promise whose resolve/reject can be called from the test.
function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

afterEach(() => {
  vi.restoreAllMocks()
})

describe('useAsync', () => {
  it('starts loading, then exposes the data', async () => {
    const d = deferred<string>()
    const { result } = renderHook(() => useAsync(() => d.promise, []))

    expect(result.current.loading).toBe(true)
    expect(result.current.data).toBeUndefined()
    expect(result.current.error).toBeNull()

    await act(async () => d.resolve('hello'))

    expect(result.current.loading).toBe(false)
    expect(result.current.data).toBe('hello')
    expect(result.current.error).toBeNull()
  })

  it('surfaces an ApiError message as the error', async () => {
    const { result } = renderHook(() =>
      useAsync(() => Promise.reject(new ApiError(500, 'Failed to load weather.')), []),
    )

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.error).toBe('Failed to load weather.')
    expect(result.current.data).toBeUndefined()
  })

  it('uses a generic message for non-ApiError failures', async () => {
    const { result } = renderHook(() =>
      useAsync(() => Promise.reject(new TypeError('NetworkError when attempting to fetch')), []),
    )

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.error).toBe('Failed to load.')
  })

  it('refetch() runs the loader again and updates the data', async () => {
    let n = 0
    const load = vi.fn(() => Promise.resolve(++n))
    const { result } = renderHook(() => useAsync(load, []))

    await waitFor(() => expect(result.current.data).toBe(1))

    act(() => result.current.refetch())
    expect(result.current.loading).toBe(true)
    expect(result.current.data).toBe(1) // previous data kept while reloading

    await waitFor(() => expect(result.current.loading).toBe(false))
    expect(result.current.data).toBe(2)
    expect(load).toHaveBeenCalledTimes(2)
  })

  it('reloads when deps change and ignores a slower earlier request', async () => {
    const requests = new Map<number, ReturnType<typeof deferred<string>>>()
    const { result, rerender } = renderHook(
      ({ id }) =>
        useAsync(() => {
          const d = deferred<string>()
          requests.set(id, d)
          return d.promise
        }, [id]),
      { initialProps: { id: 1 } },
    )

    rerender({ id: 2 })
    expect(result.current.loading).toBe(true)

    // Newer request finishes first...
    await act(async () => requests.get(2)!.resolve('second'))
    expect(result.current.data).toBe('second')
    expect(result.current.loading).toBe(false)

    // ...then the stale one finishes and must not overwrite it.
    await act(async () => requests.get(1)!.resolve('first'))
    expect(result.current.data).toBe('second')
  })

  it('ignores a slower earlier request after refetch()', async () => {
    const pending: ReturnType<typeof deferred<string>>[] = []
    const { result } = renderHook(() =>
      useAsync(() => {
        const d = deferred<string>()
        pending.push(d)
        return d.promise
      }, []),
    )

    act(() => result.current.refetch())
    expect(pending).toHaveLength(2)

    await act(async () => pending[1].resolve('new'))
    await act(async () => pending[0].resolve('old'))
    expect(result.current.data).toBe('new')
  })

  it('under StrictMode, only the surviving effect run sets state', async () => {
    const pending: ReturnType<typeof deferred<string>>[] = []
    const { result } = renderHook(
      () =>
        useAsync(() => {
          const d = deferred<string>()
          pending.push(d)
          return d.promise
        }, []),
      { reactStrictMode: true },
    )

    // StrictMode mounts, unmounts, and remounts: two loads, first one cancelled.
    expect(pending).toHaveLength(2)

    await act(async () => pending[1].resolve('kept'))
    await act(async () => pending[0].resolve('discarded'))
    expect(result.current.data).toBe('kept')
    expect(result.current.loading).toBe(false)
  })

  // React 19 silently ignores setState on an unmounted component (no warning),
  // so this can only check that nothing is logged. The `cancelled` flag that
  // guards the unmount case is the same one the superseded-request tests above
  // exercise; those fail if it is removed.
  it('does not update state after unmount', async () => {
    const consoleError = vi.spyOn(console, 'error')
    const d = deferred<string>()
    const { result, unmount } = renderHook(() => useAsync(() => d.promise, []))

    unmount()
    await act(async () => d.resolve('too late'))

    expect(result.current.data).toBeUndefined()
    expect(result.current.loading).toBe(true)
    expect(consoleError).not.toHaveBeenCalled()
  })
})
