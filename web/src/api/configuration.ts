// Author: @SaadZarook

/** The header every API response carries: how many times owl serve reloaded its configuration. */
export const CONFIGURATION_HEADER = "X-ProbeOwl-Configuration";

let seen: string | undefined;
const listeners = new Set<() => void>();

/**
 * Note the configuration a response was answered with; a new one tells every listener, once.
 *
 * own: the response answers a change this page asked for itself, such as saving a connection. Its one
 * reload is no news to the person who caused it, and the page that saved reads again what it needs.
 * A reload beyond that one happened elsewhere, and is told as any other.
 */
export function noteConfiguration(value: string | null, own = false): void {
  if (value === null) return;
  const expected = own && seen !== undefined && Number(value) === Number(seen) + 1;
  const changed = seen !== undefined && value !== seen && !expected;
  seen = value;
  if (changed) for (const listener of listeners) listener();
}

/** Be told when owl serve answers with a configuration it loaded since: by owl reload, or Reload configuration in another tab. */
export function onConfigurationReloaded(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
