# Using the web app

The web app is ProbeOwl's main screen. It talks only to `owl serve` on your own machine.

ProbeOwl's address opens on Inspect or Validate: the one last run in the application, or the one
it has probes for. Choose the **application** and the **environment** in the top bar. In Production, a red banner
says so on every screen, and every run needs a reason and a reference. A kill switch that's on
shows as a banner on every screen too.

| Screen | For |
| --- | --- |
| [Inspect](inspect.md) | A subject's current state, from any of its identifiers |
| [Validate](validate.md) | Whether a flow ran correctly for one subject |
| [Probe editor](probes.md) | Writing and testing probes, with the save checks |
| [Tables](tables.md) | The table catalog: labels, marked columns, schema imports |
| [Connectors](connectors.md) | Each connector's health, role, lag and plan access |
| [Knowledge base](knowledge-base.md) | Runbooks: the steps for a known problem, filled in from a run |
| [Compare files](compare-files.md) | Two files side by side, masked (a tool) |

**Runs** lists every investigation with its record; a run also opens on the screen that started
it, and the CLI prints its id. **Health** (scheduled checks) isn't built yet, and isn't in the
menu until it is.
