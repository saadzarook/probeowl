// Author: @SaadZarook
import { Badge, Button } from "../ui";
import * as Dialog from "@radix-ui/react-dialog";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useState, type KeyboardEvent } from "react";
import { useNavigate } from "react-router-dom";
import { searchAll, type SearchItem } from "../api/client";
import { useEntities } from "../api/useEntities";
import { useApplicationProbes } from "../api/useProbes";
import { DEMO_TRIES, tryAddress } from "../demoTries";
import { useReloadConfiguration } from "../api/useReloadConfiguration";
import { reloadSummary } from "../reload";
import { environmentFor, filling, guideMatches, looksLikeAnId, plainText, readRecent, rememberRecent, resultPath, withValue, type GuidePage } from "../search";
import { KIND_PATHS, kindsFor } from "../kinds";
import { useSelection } from "../selection";
import { useDemo } from "./DemoBanner";

// The command palette (#38): Ctrl+K anywhere, or / outside a text field. Results come from
// GET /api/search, the bundled guide's own index and a fixed list of actions.

const GROUP_TITLES: Record<SearchItem["kind"], string> = {
  application: "Applications",
  entity: "Entities",
  probe: "Probes",
  location: "Locations",
  connector: "Connectors",
  runbook: "Runbooks",
  table: "Tables",
  column: "Columns",
  run: "Runs",
};

/** What a row is, said on the row itself: a group's heading scrolls away. */
const TYPE_LABELS: Record<SearchItem["kind"], string> = {
  application: "Application",
  entity: "Entity",
  probe: "Probe",
  location: "Location",
  connector: "Connector",
  runbook: "Runbook",
  table: "Table",
  column: "Column",
  run: "Run",
};

/** How many of this application's probes and entities the palette lists before anything is typed. */
const EMPTY_STATE_MAX = 6;

interface Option {
  key: string;
  label: string;
  /** What the row is: Probe, Table, Guide page, Action. */
  type: string;
  /** Selected without an arrow key or the pointer, once something is typed. Never a row that creates or changes anything. */
  auto: boolean;
  detail?: string | null;
  labels?: string[];
  run: () => void;
}

interface Group {
  title: string;
  options: Option[];
  more?: number;
}

interface SearchPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Says what changed when a result opens in another environment: never silently. */
  onNotice: (notice: string) => void;
  /** Back to where focus was when it opened. */
  returnFocus: () => void;
}

/** Search everything ProbeOwl has loaded, and jump to it. */
export function SearchPalette({ open, onOpenChange, onNotice, returnFocus }: SearchPaletteProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="palette-overlay" />
        {/* Mounted only while open, so each opening starts empty, with the latest recent items. */}
        <PaletteBody close={() => onOpenChange(false)} onNotice={onNotice} returnFocus={returnFocus} />
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function PaletteBody({ close, onNotice, returnFocus }: { close: () => void; onNotice: (notice: string) => void; returnFocus: () => void }) {
  const { applications, application, environment, selectApplication } = useSelection();
  const demo = useDemo();
  const navigate = useNavigate();
  const reload = useReloadConfiguration();
  const id = useId();
  const [typed, setTyped] = useState("");
  const [q, setQ] = useState("");
  // What the person chose. With no application chosen, or none loaded yet, there is only everywhere.
  const [all, setEverywhere] = useState(false);
  const everywhere = all || application === undefined;
  // The row chosen with the arrows or the pointer; null until then, and again after each keystroke.
  const [chosen, setChosen] = useState<number | null>(null);
  const [recent] = useState(readRecent);

  // Searched a moment after typing stops, not on every key.
  useEffect(() => {
    const timer = setTimeout(() => setQ(typed.trim()), 150);
    return () => clearTimeout(timer);
  }, [typed]);

  const scope = everywhere ? undefined : application?.name;
  const probes = useApplicationProbes(application?.name);
  const entities = useEntities(application?.name);
  const results = useQuery({
    queryKey: ["search", q, scope ?? null],
    queryFn: () => searchAll(q, scope),
    enabled: q !== "",
    placeholderData: keepPreviousData,
    staleTime: 30_000,
    retry: false,
  });
  // MkDocs writes the guide's index next to it; read once, the first time the palette opens.
  const guide = useQuery({
    queryKey: ["guide-index"],
    queryFn: async (): Promise<GuidePage[]> => {
      const response = await fetch("/guide/search/search_index.json");
      if (!response.ok) throw new Error("the guide's index could not be read");
      const body = (await response.json()) as { docs?: GuidePage[] };
      // Read as words once, here: a tag's name is neither shown in a result nor matched.
      return (body.docs ?? []).map((page) => ({ location: page.location, title: plainText(page.title), text: plainText(page.text ?? "") }));
    },
    staleTime: Infinity,
    retry: false,
  });

  function openItem(item: Pick<SearchItem, "kind" | "application" | "id" | "title">) {
    const target = item.kind === "application" ? item.id : item.application;
    if (target && target !== application?.name) {
      const app = applications.find((a) => a.name === target);
      if (app) {
        const choice = environmentFor(app, environment);
        selectApplication(app.name, choice.environment?.name);
        if (choice.notice) onNotice(choice.notice);
      }
    }
    rememberRecent(item);
    close();
    void navigate(resultPath(item));
  }

  // Every page's text is read for each search: once per search, not once per render.
  const guidePages = useMemo(() => guideMatches(guide.data ?? [], q), [guide.data, q]);

  // From what was typed, never from a stored run: a masked subject can't be offered here.
  const idRows = looksLikeAnId(q) ? withTyped("Inspect this ID", "Validate this ID", q, true) : [];

  // Built on each render from what the palette shows: a handful of groups, cheap to rebuild.
  const groups: Group[] = (() => {
    const found: Group[] = [];
    if (q === "") {
      if (recent.length > 0) {
        found.push({
          title: "Recent",
          options: recent.map((r) => ({
            key: `recent:${r.kind}:${r.application ?? ""}:${r.id}`,
            label: r.title,
            type: TYPE_LABELS[r.kind],
            auto: false,
            detail: r.application,
            run: () => openItem(r),
          })),
        });
      }
      if (demo) {
        found.push({
          title: "Try in the demo",
          options: DEMO_TRIES.map((t) => ({
            key: `try:${t.id}`,
            label: t.label,
            type: "Demo",
            auto: false,
            detail: t.shows,
            // Filled in, never run: the demo's start page opens the screen, and the person presses the button.
            run: () => go(tryAddress(t.id)),
          })),
        });
      }
      if (application) {
        const own = (kind: "probe" | "entity", all: { name: string; title: string; detail: string | null }[]): Group => ({
          title: `${GROUP_TITLES[kind]} in ${application.title}`,
          more: Math.max(all.length - EMPTY_STATE_MAX, 0),
          options: all.slice(0, EMPTY_STATE_MAX).map((it) => ({
            key: `own:${kind}:${it.name}`,
            label: it.title,
            type: TYPE_LABELS[kind],
            auto: false,
            detail: it.detail,
            run: () => openItem({ kind, application: application.name, id: it.name, title: it.title }),
          })),
        });
        found.push(own("probe", (probes.data ?? []).map((p) => ({ name: p.name, title: p.title, detail: p.entity }))));
        found.push(own("entity", (entities.data ?? []).map((e) => ({ name: e.entity, title: e.title, detail: e.root_key }))));
      }
    }
    const matched = results.data?.groups ?? [];
    // A pasted ID with nothing stored under it is most likely a subject to look up: offered first.
    if (idRows.length > 0 && matched.length === 0) found.push({ title: "This ID", options: idRows });
    for (const group of q === "" ? [] : matched) {
      found.push({
        title: GROUP_TITLES[group.kind],
        more: group.more,
        options: group.items.map((item) => ({
          key: `${item.kind}:${item.application ?? ""}:${item.id}`,
          label: item.title,
          type: TYPE_LABELS[item.kind],
          auto: true,
          detail: [item.detail, everywhere && item.application ? item.application : null].filter(Boolean).join(" · ") || null,
          labels: item.labels,
          run: () => openItem(item),
        })),
      });
    }
    if (guidePages.length > 0) {
      found.push({
        title: "Guide",
        options: guidePages.map((page) => ({
          key: `guide:${page.location}`,
          label: page.title,
          type: "Guide page",
          auto: true,
          run: () => {
            close();
            window.location.assign(`/guide/${page.location}`);
          },
        })),
      });
    }
    if (idRows.length > 0 && matched.length > 0) found.push({ title: "This ID", options: idRows });
    found.push({ title: "Actions", options: actions() });
    return found.filter((g) => g.options.length > 0);
  })();

  function actions(): Option[] {
    const action = (key: string, label: string, run: () => void): Option => ({ key: `action:${key}`, label, type: "Action", auto: false, run });
    const all: Option[] = [
      action("new-entity", "New entity", () => go("/probes/new-entity")),
      action("new-probe", "New probe", () => go("/probes?new=validate")),
      // Not offered in owl demo, where nothing can be added.
      ...(demo ? [] : [action("add-connection", "Add connection", () => go("/connectors/new"))]),
      action("reload", "Reload configuration", () => {
        close();
        reload.mutate(undefined, {
          onSuccess: (report) => onNotice(reloadSummary(report).join(" ")),
          onError: (error) => onNotice(error.message),
        });
      }),
    ];
    if (q === "") return all;
    const matching = all.filter((a) => a.label.toLowerCase().includes(q.toLowerCase()));
    // What was typed isn't shaped like an ID, but may still be one: offered last.
    return idRows.length > 0 ? matching : [...matching, ...withTyped(`Inspect "${q}"`, `Validate "${q}"`, null, false)];
  }

  // Filled in, never run: the person presses Inspect or Validate there.
  // Only the kinds with a probe that takes what was typed, the likeliest first (#219): the other
  // would open a screen with nothing to run it on.
  function withTyped(inspect: string, validate: string, detail: string | null, auto: boolean): Option[] {
    const labels = { inspect, validate };
    return kindsFor(probes.data ?? [], entities.data ?? [], q).map(({ kind, hint }) => ({
      key: `action:${kind}`,
      label: labels[kind],
      type: "Action",
      auto,
      // An ID that fits no pattern there is still offered, with what one looks like.
      detail: detail !== null && hint ? `${detail} · ${hint}` : detail,
      run: () => go(withValue(KIND_PATHS[kind], q), filling()),
    }));
  }

  function go(path: string, state?: { fill: string }) {
    close();
    void navigate(path, { state });
  }

  const flat = groups.flatMap((g) => g.options);
  // Before anything is typed nothing is selected, so Enter does nothing. After, the first row
  // that only opens something; one that creates or changes something waits for an arrow key.
  const first = q === "" ? -1 : flat.findIndex((o) => o.auto);
  const current = chosen !== null && chosen < flat.length ? chosen : first;
  const optionId = (index: number) => `${id}-option-${index}`;

  function onKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === "ArrowDown" && flat.length > 0) {
      event.preventDefault();
      setChosen((current + 1) % flat.length);
    } else if (event.key === "ArrowUp" && flat.length > 0) {
      event.preventDefault();
      setChosen(current <= 0 ? flat.length - 1 : current - 1);
    } else if (event.key === "Enter") {
      event.preventDefault();
      flat[current]?.run();
    }
  }

  const nothing = q !== "" && results.isSuccess && results.data.groups.length === 0;
  const pages = guidePages.length;

  let index = -1;
  return (
    <Dialog.Content
      className="palette"
      aria-describedby={`${id}-hint`}
      onCloseAutoFocus={(event) => {
        // Opened by a shortcut, not a Radix trigger: focus goes back where it was.
        event.preventDefault();
        returnFocus();
      }}
    >
      <Dialog.Title className="sr-only">Search</Dialog.Title>
      <p id={`${id}-hint`} className="sr-only">
        Type to search. Up and down arrows move through the results, Enter opens one, Escape closes.
      </p>
      <input
        className="palette-input"
        role="combobox"
        aria-label="Search"
        aria-expanded="true"
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        aria-activedescendant={current >= 0 ? optionId(current) : undefined}
        placeholder="Search probes, entities, tables, runs, the guide…"
        autoComplete="off"
        spellCheck={false}
        value={typed}
        onChange={(e) => {
          setTyped(e.target.value);
          setChosen(null);
        }}
        onKeyDown={onKey}
      />
      {application && (
        <fieldset className="palette-scope">
          <legend className="sr-only">Search in</legend>
          <label>
            <input type="radio" name={`${id}-scope`} checked={!everywhere} onChange={() => setEverywhere(false)} />
            <span>This application</span>
          </label>
          <label>
            <input type="radio" name={`${id}-scope`} checked={everywhere} onChange={() => setEverywhere(true)} />
            <span>All</span>
          </label>
        </fieldset>
      )}
      {results.isFetching && <p className="hint" aria-busy="true">Searching…</p>}
      {results.isError && (
        <div role="alert" className="error-state">
          <p>{results.error.message}</p>
          <Button type="button" onClick={() => void results.refetch()}>
            Retry
          </Button>
        </div>
      )}
      {nothing && (
        <div className="palette-nothing" role="status">
          <p>
            No probe, entity, table or run in {scope && application ? application.title : "any application"} matches "{q}".
            {pages > 0 ? " The guide has pages on it, below." : ""}
          </p>
          {pages === 0 && <p className="hint">Search matches names and titles as they are written.</p>}
          <p className="palette-ways">
            {scope !== undefined && (
              <Button type="button" variant="outline" onClick={() => setEverywhere(true)}>
                Search all applications
              </Button>
            )}
            {pages === 0 && <a href="/guide/">Look in the guide</a>}
          </p>
        </div>
      )}
      {guide.isError && q !== "" && <p className="hint">The guide's pages can't be searched here: its index wasn't found.</p>}
      {/* Busy from the first key until what was typed has been searched for. */}
      <div id={`${id}-list`} role="listbox" aria-label="Results" aria-busy={typed.trim() !== q || results.isFetching} className="palette-list">
        {groups.map((group, at) => (
          // By its place, not its title: an id can't hold the spaces a title has.
          <div key={group.title} role="group" aria-labelledby={`${id}-group-${at}`}>
            <p id={`${id}-group-${at}`} className="palette-group" role="presentation">
              {group.title}
              {group.more ? <span className="hint"> · {group.more} more</span> : null}
            </p>
            {group.options.map((option) => {
              index += 1;
              const mine = index;
              return (
                <div
                  key={option.key}
                  id={optionId(mine)}
                  role="option"
                  aria-selected={mine === current}
                  className="palette-option"
                  onMouseMove={() => setChosen(mine)}
                  onClick={() => option.run()}
                >
                  <span className="palette-what">
                    <span>{option.label}</span>
                    {option.detail && <span className="hint"> {option.detail}</span>}
                    {(option.labels ?? []).map((label) => (
                      <Badge key={label} className="ml-2">
                        {label}
                      </Badge>
                    ))}
                  </span>
                  <span className="palette-type">{option.type}</span>
                </div>
              );
            })}
          </div>
        ))}
      </div>
      {/* For the eye; the same is said to a screen reader in the hint above. */}
      <p className="palette-keys" aria-hidden="true">
        <kbd>↑</kbd>
        <kbd>↓</kbd> move · <kbd>Enter</kbd> open · <kbd>Esc</kbd> close
      </p>
    </Dialog.Content>
  );
}
