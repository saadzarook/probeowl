// Author: @SaadZarook
import { Link, useLocation } from "react-router-dom";
import { buttonClass } from "../ui";
import { EmptyState } from "../components/EmptyState";

/** An address no screen answers to: it says so, and never shows another screen in its place. */
export function NotFoundPage() {
  const { pathname } = useLocation();
  return (
    <EmptyState level={1} title="No screen at this address" message={<>Nothing in ProbeOwl answers to <code>{pathname}</code>. The menu lists every screen.</>}>
      <Link className={buttonClass()} to="/inspect">Go to Inspect</Link>
    </EmptyState>
  );
}
