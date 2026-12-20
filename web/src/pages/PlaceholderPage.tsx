// Author: @SaadZarook
import { EmptyState } from "../components/EmptyState";
import type { NavItem } from "../routes";

/** Placeholder for a screen that is not built yet. */
export function PlaceholderPage({ item }: { item: NavItem }) {
  return (
    <>
      <div className="page-header">
        <h1>{item.label}</h1>
        <p>{item.subtitle}</p>
      </div>
      <EmptyState title={`${item.label} is not built yet`} message="It will be in the menu when it is. Nothing is missing from what you can do today." />
    </>
  );
}
