// Author: @SaadZarook
import { useEffect, useState } from "react";

// Whether the reminder was shown since the page loaded: it is said after the first write only (#217).
let said = false;

/** "Review and commit it with git", once: after the first write, not after every one. */
export function GitHint() {
  const [show] = useState(() => !said);
  useEffect(() => {
    said = true;
  }, []);
  return show ? <> Review and commit it with git.</> : null;
}
