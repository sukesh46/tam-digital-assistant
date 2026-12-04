import { describe, expect, it } from 'vitest'
import { pipelineStatusLine } from './labels'

describe('pipelineStatusLine', () => {
  it('maps stages to friendly lines without jargon', () => {
    expect(pipelineStatusLine('collect_cost', [])).toBe('Collecting data')
    expect(pipelineStatusLine('assume_roles', [])).toBe('Checking access')
    expect(pipelineStatusLine('normalise', [])).toBe('Preparing your data')
    expect(pipelineStatusLine('build', [])).toBe('Writing the deck')
    expect(pipelineStatusLine('publish', [])).toBe('Publishing your file')
  })

  it('falls back to the running step, then a neutral line', () => {
    expect(
      pipelineStatusLine(undefined, [
        { key: 'a', state: 'done' },
        { key: 'build', state: 'running' },
      ]),
    ).toBe('Writing the deck')
    expect(pipelineStatusLine(undefined, undefined)).toBe('Starting')
    expect(pipelineStatusLine('something_new', [])).toBe('Working')
  })

  it('moves a lingering collection stage on once every bar is complete', () => {
    expect(pipelineStatusLine('collect_inv_sec', [], true)).toBe('Preparing your data')
    expect(pipelineStatusLine('build', [], true)).toBe('Writing the deck')
  })
})
