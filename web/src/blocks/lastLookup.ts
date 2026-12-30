// Author: @SaadZarook

// The entity graph's last finished lookup of its sample, for a block's value field when the probe
// has had no test run yet (#319). Only the run's id is kept, and only until the page is reloaded:
// the run itself is read again from owl serve, masked as it was stored.

const last = new Map<string, string>();

const key = (application: string, entity: string, environment: string) => `${application}/${entity}/${environment}`;

/** Remember the run that last looked this entity's sample up in this environment. */
export function rememberLookup(application: string, entity: string, environment: string, run: string): void {
  last.set(key(application, entity, environment), run);
}

/** The run that last looked this entity's sample up here, if the entity graph made one since the page loaded. */
export function lastLookup(application: string | undefined, entity: string | undefined, environment: string | undefined): string | undefined {
  if (application === undefined || entity === undefined || environment === undefined) return undefined;
  return last.get(key(application, entity, environment));
}
