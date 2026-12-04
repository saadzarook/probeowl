// Author: @SaadZarook

// The sample an entity was built against in the entity graph, kept for this browser session only,
// so that its first Validate probe can be run on it (#168). Never in the URL: a sample can be an
// email or a phone number, and a URL ends up in the history.

/** One real subject's ID, as typed in the graph, and the environment it was looked up in. */
export interface Sample {
  value: string;
  environment: string;
}

const sampleKey = (application: string, entity: string) => `probeowl:entity-sample:${application}:${entity}`;

/** Keep the sample an entity was just written with. */
export function rememberSample(application: string, entity: string, sample: Sample): void {
  try {
    window.sessionStorage.setItem(sampleKey(application, entity), JSON.stringify(sample));
  } catch {
    // Not kept: Validate on the sample isn't offered, and Validate asks for an ID as usual.
  }
}

/** The sample an entity was written with in this session, if any. */
export function sampleOf(application: string, entity: string): Sample | undefined {
  try {
    const raw = window.sessionStorage.getItem(sampleKey(application, entity));
    const parsed = raw ? (JSON.parse(raw) as Partial<Sample>) : {};
    return typeof parsed.value === "string" && parsed.value !== "" && typeof parsed.environment === "string" ? { value: parsed.value, environment: parsed.environment } : undefined;
  } catch {
    // Storage blocked or unreadable: no sample, so Validate asks for an ID as usual.
    return undefined;
  }
}

/** What Validate is opened with by Validate on the sample: the value travels in the page's state. */
export interface ValidateOnSample {
  value: string;
}

/** The value Validate was opened with, from a link's state, if it carries one. */
export function sampleFromState(state: unknown): string | undefined {
  const value: unknown = state !== null && typeof state === "object" && "value" in state ? state.value : undefined;
  return typeof value === "string" && value !== "" ? value : undefined;
}
