import type { RegistryResponse } from '../lib/registryTypes'

export const registryFixture = (): RegistryResponse => ({
  version: 3,
  updated_at: '2026-12-01T00:00:00Z',
  organisations: [
    {
      org_id: 'acme',
      display_name: 'Acme Corp',
      management_id: '111122223333',
      management_status: 'verified',
      verified_at: '2026-11-30T09:00:00Z',
      accounts: [
        { account_id: '444455556666', name: 'prod-api', environment: 'prod', status: 'verified' },
        { account_id: '555566667777', name: 'dev-api', environment: 'dev', status: 'unverified' },
        { account_id: '666677778888', name: 'stg-api', environment: 'staging', status: 'verified' },
      ],
    },
    {
      org_id: 'beta',
      display_name: 'Beta Ltd',
      management_id: '999988887777',
      management_status: 'verified',
      accounts: [
        { account_id: '777788889999', name: 'beta-core', environment: 'prod', status: 'verified' },
        { account_id: '888899990000', name: 'beta-data', environment: 'prod', status: 'verified' },
      ],
    },
  ],
})

export function bigOrg(count: number): RegistryResponse {
  return {
    version: 1,
    organisations: [
      {
        org_id: 'big',
        display_name: 'Big Org',
        management_id: null,
        management_status: 'unverified',
        accounts: Array.from({ length: count }, (_, i) => ({
          account_id: String(100000000000 + i),
          name: `acct-${i}`,
          environment: 'prod',
          status: 'verified',
        })),
      },
    ],
  }
}
