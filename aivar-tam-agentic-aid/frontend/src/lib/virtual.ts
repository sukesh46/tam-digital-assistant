/** Organisations with more accounts than this render their rows through a nested virtual list. */
export const VIRTUALISE_ACCOUNTS_ABOVE = 40

export function shouldVirtualiseAccounts(count: number): boolean {
  return count > VIRTUALISE_ACCOUNTS_ABOVE
}
