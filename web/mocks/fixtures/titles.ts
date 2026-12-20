// Author: @SaadZarook
import type { Run } from "../../src/api/client";

/** The examples' expectation titles, by rule: `npm run check:mocks` holds them to examples/. */
export const EXAMPLE_TITLES: Record<string, string> = {
  "record.status in ['succeeded', 'failed', 'pending']": "The top-up has a status we know",
  "payment.amount == record.amount": "The provider charged the top-up's amount",
  "payment.currency == record.currency": "The provider charged in the top-up's currency",
  "count(webhook) >= 1": "The provider's webhook arrived",
  "count(ledger) == 2": "The ledger has exactly one double entry",
  "sum(ledger.amount where direction == 'credit') == sum(ledger.amount where direction == 'debit')": "The ledger's credits equal its debits",
  "record.ledger_txn_id == null": "No ledger entry was linked to a failed top-up",
  "payment.status != 'captured'": "The provider did not capture a failed top-up",
  "count(cards where status == 'active') <= 1": "At most one active card",
  "all(cards where status == 'active', valid_to > now())": "No active card is past its end date",
  "all(cards, controller.status == status)": "The door controller agrees with the database",
};

/** A run as owl serve returns it: each expectation with the title its probe gives it. */
export const withTitles = (run: Run): Run => ({
  ...run,
  expectations: (run.expectations ?? []).map((e) => ({ ...e, title: e.title ?? EXAMPLE_TITLES[e.expectation] ?? null })),
});
