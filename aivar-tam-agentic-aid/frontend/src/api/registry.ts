import {
  mergeRegistryResult,
  portfolioToRegistry,
  type RegistrySnapshot,
} from '../lib/registryFetch'
import { getPortfolio, getRegistry } from './client'
import { ApiError } from './types'

/**
 * Fetch the registry conditionally. 304 keeps `prev`. The legacy /portfolio
 * shape is used only when /registry does not exist (404); every other error,
 * notably 403 registry_access_denied, is surfaced to the caller.
 */
export async function loadRegistry(
  prev: RegistrySnapshot | undefined,
  signal?: AbortSignal,
): Promise<RegistrySnapshot> {
  try {
    return mergeRegistryResult(prev, await getRegistry(signal, prev?.etag))
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      return { data: portfolioToRegistry(await getPortfolio(signal)) }
    }
    throw err
  }
}
