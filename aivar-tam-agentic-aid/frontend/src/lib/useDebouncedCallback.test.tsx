import { act, renderHook } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { useDebouncedCallback } from './useDebouncedCallback'

afterEach(() => vi.useRealTimers())

describe('useDebouncedCallback', () => {
  it('only fires the last call after the delay', () => {
    vi.useFakeTimers()
    const fn = vi.fn()
    const { result } = renderHook(() => useDebouncedCallback(fn, 150))
    act(() => {
      result.current('a')
      result.current('ab')
    })
    act(() => vi.advanceTimersByTime(150))
    expect(fn).toHaveBeenCalledTimes(1)
    expect(fn).toHaveBeenCalledWith('ab')
  })

  it('cancels a pending call on unmount', () => {
    vi.useFakeTimers()
    const fn = vi.fn()
    const { result, unmount } = renderHook(() => useDebouncedCallback(fn, 150))
    act(() => result.current('x'))
    unmount()
    expect(vi.getTimerCount()).toBe(0)
    act(() => vi.advanceTimersByTime(500))
    expect(fn).not.toHaveBeenCalled()
  })
})
