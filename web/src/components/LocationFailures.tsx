// Author: @SaadZarook
import { Button } from "../ui";
import { PII_MASKED, ROW_CEILING, type Failure } from "../locationChecks";

interface LocationFailuresProps {
  location: string;
  failures: Failure[];
  /** The fix on the location's box, when the catalog lacks something it needs: "Mark card_id as a link". */
  boxFix: string | undefined;
  rowCeiling: number | undefined;
  onLowerMaxRows: (rows: number) => void;
  onMaskPii: () => void;
  /** Selects the location's box, whose panel offers the fix. */
  onShowFix: () => void;
}

/** A location's failed save checks, each with its fix where one is known. The location stays until the person removes it. */
export function LocationFailures({ location, failures, boxFix, rowCeiling, onLowerMaxRows, onMaskPii, onShowFix }: LocationFailuresProps) {
  if (failures.length === 0) return null;
  return (
    <section className="location-failures" aria-label={`Save checks failed for ${location}`}>
      <ul className="form-error">
        {failures.map((f) => (
          <li key={`${f.check}: ${f.message}`}>
            <strong>{f.check}</strong>: {f.message}
            {f.check === ROW_CEILING && rowCeiling !== undefined && (
              <Button variant="outline" type="button" onClick={() => onLowerMaxRows(rowCeiling)}>
                Lower max_rows to {rowCeiling}
              </Button>
            )}
            {f.check === PII_MASKED && (
              <Button variant="outline" type="button" onClick={onMaskPii}>
                Mask the catalog's PII columns
              </Button>
            )}
          </li>
        ))}
      </ul>
      {boxFix && (
        // The catalog's fixes are written from the box, with what they write and its preview.
        <Button variant="outline" type="button" onClick={onShowFix}>
          Fix on its box: {boxFix}
        </Button>
      )}
    </section>
  );
}
