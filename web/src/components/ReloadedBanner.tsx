// Author: @SaadZarook
import { Button } from "../ui";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { onConfigurationReloaded } from "../api/configuration";

/**
 * When owl serve answers with a configuration it loaded since this page did (owl reload in a terminal,
 * or Reload configuration in another tab), every screen reads again and this says so. Drafts are kept:
 * the Probe editor checks them again against the new entities.
 */
export function ReloadedBanner() {
  const client = useQueryClient();
  // Where it was said: it is about the screen that was open, so it goes when the person moves on.
  const [reloaded, setReloaded] = useState<string>();
  const { pathname } = useLocation();

  useEffect(
    () =>
      onConfigurationReloaded(() => {
        void client.invalidateQueries();
        setReloaded(window.location.pathname);
      }),
    [client],
  );

  if (reloaded !== pathname) return null;
  return (
    <div className="reload-banner" role="status">
      <span>owl serve reloaded its configuration. This screen now shows the new one; drafts are kept and checked again.</span>
      <Button variant="outline" type="button" onClick={() => setReloaded(undefined)}>
        Dismiss
      </Button>
    </div>
  );
}
