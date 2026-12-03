import { X } from 'lucide-react'
import { useEffect, useRef } from 'react'

/** Transient status message: dismiss button plus auto-timeout. */
export function Toast({
  message,
  onDismiss,
  timeoutMs = 8000,
}: {
  message: string
  onDismiss: () => void
  timeoutMs?: number
}) {
  // Keep the latest callback without restarting the timer on every render.
  const dismiss = useRef(onDismiss)
  useEffect(() => {
    dismiss.current = onDismiss
  }, [onDismiss])

  useEffect(() => {
    const t = setTimeout(() => dismiss.current(), timeoutMs)
    return () => clearTimeout(t)
  }, [message, timeoutMs])

  return (
    <div
      className="flex items-start justify-between gap-3 rounded-[12px] bg-navy-50 px-3 py-2 text-sm text-navy-900"
      role="status"
    >
      <span>{message}</span>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss message"
        className="rounded p-0.5 text-navy-700 hover:bg-navy-100"
      >
        <X size={14} aria-hidden />
      </button>
    </div>
  )
}
