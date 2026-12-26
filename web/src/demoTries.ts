// Author: @SaadZarook
import { useState } from "react";
import { useLocation } from "react-router-dom";
import type { Reason } from "./api/client";

/** One planted case of the demo's data, and the screen that shows it. */
export interface DemoTry {
  id: string;
  /** What the link says. */
  label: string;
  /** What the result will show, said before the person presses anything. */
  shows: string;
  application: string;
  /** The screen and what it is filled with; nothing runs until the person presses the button. */
  to: string;
}

/** Three things to try, each a planted fault (docs/owl-demo.md). The first is where the demo opens. */
export const DEMO_TRIES: DemoTry[] = [
  {
    id: "ledger-missing",
    label: "Validate top-up tp_91f2c7",
    shows: "it was charged, but the ledger has no entries for it",
    application: "demo_wallet",
    to: "/validate?entity=topup&probe=topup_completed&value=tp_91f2c7",
  },
  {
    id: "ledger-link",
    label: "Validate top-up tp_93b001",
    shows: "it has no link to the ledger, so the ledger is Blocked",
    application: "demo_wallet",
    to: "/validate?entity=topup&probe=topup_completed&value=tp_93b001",
  },
  {
    id: "cards",
    label: "Inspect visitor VP00012931",
    shows: "three cards, and a different problem with each",
    application: "demo_card_access",
    to: "/inspect?value=VP00012931",
  },
];

/** The demo's environment that is not Production: every try opens there. */
export const DEMO_ENVIRONMENT = "uat";

/** The address that opens one try: the application is chosen there, then its screen opens. */
export function tryAddress(id: string): string {
  return `/?try=${id}`;
}

/** What the demo's start page hands the screen it opens. An address cannot carry it. */
export const FROM_A_TRY = { demoTry: true };

function fromATry(state: unknown): boolean {
  return typeof state === "object" && state !== null && (state as Record<string, unknown>)["demoTry"] === true;
}

/**
 * A form's reason. Opened from one of the demo's tries it starts as Proactive check, so the first
 * result is one press away; never in Production, and never once the person has chosen.
 */
export function useReason(production: boolean): [Reason | "", (reason: Reason | "") => void] {
  const location = useLocation();
  const [tried] = useState(() => fromATry(location.state));
  const [chosen, setChosen] = useState<Reason | "" | undefined>(undefined);
  const reason = chosen ?? (tried && !production ? "proactive_check" : "");
  return [reason, setChosen];
}
