import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { Toast } from './Toast'

afterEach(() => vi.useRealTimers())

describe('Toast', () => {
  it('dismisses via the button', async () => {
    const onDismiss = vi.fn()
    render(<Toast message="2 accounts were removed" onDismiss={onDismiss} />)
    expect(screen.getByRole('status')).toHaveTextContent('2 accounts were removed')
    await userEvent.click(screen.getByRole('button', { name: /dismiss/i }))
    expect(onDismiss).toHaveBeenCalledTimes(1)
  })

  it('auto-dismisses after the timeout and cleans up on unmount', () => {
    vi.useFakeTimers()
    const onDismiss = vi.fn()
    const { unmount } = render(<Toast message="hi" onDismiss={onDismiss} timeoutMs={5000} />)
    act(() => vi.advanceTimersByTime(4999))
    expect(onDismiss).not.toHaveBeenCalled()
    act(() => vi.advanceTimersByTime(1))
    expect(onDismiss).toHaveBeenCalledTimes(1)

    onDismiss.mockClear()
    const second = render(<Toast message="again" onDismiss={onDismiss} timeoutMs={5000} />)
    second.unmount()
    unmount()
    expect(vi.getTimerCount()).toBe(0)
    expect(onDismiss).not.toHaveBeenCalled()
  })
})
