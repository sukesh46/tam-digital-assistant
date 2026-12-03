import { describe, expect, it } from 'vitest'
import { accountRunChip, registryStatusChip } from './labels'

describe('registryStatusChip', () => {
  it('gives a text label and tone per status', () => {
    expect(registryStatusChip('verified')).toEqual({ label: 'Verified', tone: 'green' })
    expect(registryStatusChip('unverified')).toEqual({ label: 'Unverified', tone: 'amber' })
    expect(registryStatusChip('unreachable')).toEqual({ label: 'Unreachable', tone: 'red' })
    expect(registryStatusChip(undefined)).toEqual({ label: 'Unknown', tone: 'grey' })
  })
})

describe('accountRunChip', () => {
  it('maps backend account_status values', () => {
    expect(accountRunChip('queued').tone).toBe('grey')
    expect(accountRunChip('running').tone).toBe('blue')
    expect(accountRunChip('ok')).toEqual({ label: 'Done', tone: 'green' })
    expect(accountRunChip('partial').tone).toBe('amber')
    expect(accountRunChip('failed').tone).toBe('red')
    expect(accountRunChip('timed_out')).toEqual({ label: 'Timed out', tone: 'red' })
    expect(accountRunChip('???').label).toBe('???')
  })
})
