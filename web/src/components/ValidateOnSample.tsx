// Author: @SaadZarook
import { Link } from "react-router-dom";
import { sampleOf, type ValidateOnSample as State } from "../samples";
import { useSelection } from "../selection";
import { buttonClass } from "../ui";

interface ValidateOnSampleProps {
  application: string;
  entity: string;
  probe: string;
  /** The environment the probe was saved in, which Validate will run in. */
  environment: string;
}

/**
 * Validate on the sample (#168): a saved Validate probe, run on the subject its entity was built
 * against in the graph. It opens Validate with the entity, the probe and the sample filled in;
 * nothing runs until the person gives a reason, and a reference in Production, and presses Validate.
 */
export function ValidateOnSample({ application, entity, probe, environment }: ValidateOnSampleProps) {
  const { application: chosen } = useSelection();
  const sample = sampleOf(application, entity);
  if (sample === undefined) return null;
  if (sample.environment !== environment) {
    const title = chosen?.environments.find((e) => e.name === sample.environment)?.title ?? sample.environment;
    return <p className="hint">Its sample was looked up in {title}: choose {title} in the top bar to validate on it.</p>;
  }
  const state: State = { value: sample.value };
  return (
    <div className="flex flex-col items-start gap-2">
      <Link className={buttonClass()} to={`/validate?entity=${encodeURIComponent(entity)}&probe=${encodeURIComponent(probe)}`} state={state}>
        Validate on the sample
      </Link>
      <p className="hint m-0">
        {sample.value}, the subject {entity} was built against. Nothing runs until you press Validate.
      </p>
    </div>
  );
}
