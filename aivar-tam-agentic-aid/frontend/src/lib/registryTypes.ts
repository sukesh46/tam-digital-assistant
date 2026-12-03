/** Registry shapes shared by API client and UI libs. */

export type ManagementStatus = 'unverified' | 'verified' | 'unreachable'

export interface RegistryAccount {
  account_id: string
  name: string
  environment?: string | null
  status?: string
  added_at?: string | null
}

export interface RegistryOrganisation {
  org_id: string
  display_name: string
  management_id: string | null
  management_status: ManagementStatus | string
  readonly_role_name?: string | null
  external_id_param?: string | null
  verified_at?: string | null
  accounts: RegistryAccount[]
}

export interface RegistryResponse {
  version: number
  updated_at?: string | null
  organisations: RegistryOrganisation[]
}

export type ModeReason =
  | 'user_opted_out'
  | 'spans_organisations'
  | 'management_unverified'
  | null
