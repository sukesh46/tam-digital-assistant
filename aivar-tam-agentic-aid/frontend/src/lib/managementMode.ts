import type { ModeReason, RegistryOrganisation } from './registryTypes'

export interface ManagementModeResult {
  qualifies: boolean
  mode: 1 | 2
  management_id: string | null
  mode_reason: ModeReason
}

/**
 * Mirrors backend resolve_management_mode (Phase 7.5).
 * Switch is shown only when qualifies === true.
 */
export function managementMode(
  selection: string[],
  organisations: RegistryOrganisation[],
  useManagement: boolean,
): ManagementModeResult {
  const accountToOrg = new Map<string, string>()
  const orgById = new Map<string, RegistryOrganisation>()
  for (const org of organisations) {
    orgById.set(org.org_id, org)
    for (const a of org.accounts) {
      accountToOrg.set(a.account_id, org.org_id)
    }
  }

  const orgIds = new Set<string>()
  for (const id of selection) {
    const oid = accountToOrg.get(id)
    if (oid) orgIds.add(oid)
  }

  const singleOrg = orgIds.size === 1
  const org = singleOrg ? orgById.get([...orgIds][0]!) : undefined
  // The switch is offered only for one organisation whose management account
  // is both known and verified.
  const qualifies =
    org !== undefined &&
    org.management_status === 'verified' &&
    Boolean(org.management_id)

  if (!useManagement) {
    return {
      qualifies,
      mode: 2,
      management_id: null,
      mode_reason: 'user_opted_out',
    }
  }
  if (!singleOrg) {
    return {
      qualifies: false,
      mode: 2,
      management_id: null,
      mode_reason: 'spans_organisations',
    }
  }
  if (!qualifies) {
    return {
      qualifies: false,
      mode: 2,
      management_id: null,
      mode_reason: 'management_unverified',
    }
  }
  return {
    qualifies: true,
    mode: 1,
    management_id: org!.management_id,
    mode_reason: null,
  }
}
