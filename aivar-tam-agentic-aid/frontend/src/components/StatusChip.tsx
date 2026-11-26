type Tone = 'green' | 'red' | 'amber' | 'blue' | 'grey' | 'muted'

const TONES: Record<Tone, string> = {
  green: 'bg-chip-green-bg text-chip-green-text',
  red: 'bg-chip-red-bg text-chip-red-text',
  amber: 'bg-[#FFF6E5] text-chip-amber',
  blue: 'bg-chip-blue-bg text-chip-blue-text',
  grey: 'bg-tile-bg text-muted',
  muted: 'bg-tile-bg text-muted',
}

export function StatusChip({
  label,
  tone = 'muted',
  dot,
}: {
  label: string
  tone?: Tone
  dot?: boolean
}) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-[8px] px-2.5 py-1 text-[11px] font-semibold tracking-wide ${TONES[tone]}`}
    >
      {dot ? (
        <span
          className={`h-1.5 w-1.5 rounded-full ${
            tone === 'amber'
              ? 'bg-chip-amber'
              : tone === 'green'
                ? 'bg-chip-green-text'
                : tone === 'red'
                  ? 'bg-chip-red-text'
                  : 'bg-blue-4'
          }`}
          aria-hidden
        />
      ) : null}
      {label}
    </span>
  )
}
