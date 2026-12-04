import { describe, expect, it } from 'vitest'
import { registryFixture } from '../test/fixtures'
import { buildPickerRows, recognisedOrganisations } from './picker'

const base = () => ({
  organisations: registryFixture().organisations,
  query: '',
  collapsed: () => false,
  selected: new Set<string>(),
  recent: [] as string[],
})
const labels = (rows: ReturnType<typeof buildPickerRows>) =>
  rows.map((r) => (r.kind === 'org' ? `# ${r.org.display_name}` : r.account.name))

describe('recognisedOrganisations', () => {
  it('keeps verified accounts only and drops empty customers', () => {
    const orgs = registryFixture().organisations
    orgs[1]!.accounts.forEach((a) => (a.status = 'unverified'))
    const out = recognisedOrganisations(orgs)
    expect(out.map((o) => o.org_id)).toEqual(['acme'])
    expect(out[0]!.accounts.map((a) => a.name)).toEqual(['prod-api', 'stg-api'])
  })

  it('treats accounts without a status as not recognised', () => {
    const orgs = registryFixture().organisations
    delete orgs[0]!.accounts[0]!.status
    expect(recognisedOrganisations(orgs)[0]!.accounts.map((a) => a.name)).toEqual(['stg-api'])
  })
})

describe('buildPickerRows', () => {
  it('lists customers alphabetically with accounts by name', () => {
    expect(labels(buildPickerRows(base()))).toEqual([
      '# Acme Corp',
      'prod-api',
      'stg-api',
      '# Beta Ltd',
      'beta-core',
      'beta-data',
    ])
  })

  it('pins the management account first and flags it', () => {
    const input = base()
    input.organisations[0]!.management_id = '666677778888'
    const rows = buildPickerRows(input)
    expect(labels(rows).slice(0, 3)).toEqual(['# Acme Corp', 'stg-api', 'prod-api'])
    expect(rows[1]).toMatchObject({ kind: 'account', management: true })
  })

  it('puts recent accounts, and their customer, first', () => {
    const input = { ...base(), recent: ['888899990000', '666677778888'] }
    expect(labels(buildPickerRows(input))).toEqual([
      '# Beta Ltd',
      'beta-data',
      'beta-core',
      '# Acme Corp',
      'stg-api',
      'prod-api',
    ])
  })

  it('matches id, name, customer and environment; every word must match', () => {
    const q = (query: string) => labels(buildPickerRows({ ...base(), query }))
    expect(q('444455556666')).toEqual(['# Acme Corp', 'prod-api'])
    expect(q('BETA-CORE')).toEqual(['# Beta Ltd', 'beta-core'])
    expect(q('beta')).toEqual(['# Beta Ltd', 'beta-core', 'beta-data'])
    expect(q('staging')).toEqual(['# Acme Corp', 'stg-api'])
    expect(q('acme prod')).toEqual(['# Acme Corp', 'prod-api'])
    expect(q('acme beta')).toEqual([])
    expect(q('dev-api')).toEqual([]) // unverified, never listed
  })

  it('hides accounts of collapsed customers unless searching', () => {
    const collapsed = (id: string) => id === 'acme'
    expect(labels(buildPickerRows({ ...base(), collapsed })).slice(0, 2)).toEqual([
      '# Acme Corp',
      '# Beta Ltd',
    ])
    const searched = buildPickerRows({ ...base(), collapsed, query: 'acme' })
    expect(labels(searched)).toEqual(['# Acme Corp', 'prod-api', 'stg-api'])
  })

  it('counts selected accounts on the header and clips it to listed accounts', () => {
    const rows = buildPickerRows({
      ...base(),
      query: 'prod',
      selected: new Set(['444455556666', '666677778888']),
    })
    const header = rows[0]!
    expect(header).toMatchObject({ kind: 'org', selected: 1 })
    if (header.kind === 'org') {
      expect(header.org.accounts.map((a) => a.name)).toEqual(['prod-api'])
    }
  })
})
