# `lib/` — the JavaScript that the network graph needs

These files are not our code. `pyvis` writes them next to the HTML file that it makes. The
Dashboard shows that file in an iframe.

| Directory | Contents |
|---|---|
| `vis-9.1.2/` | vis-network 9.1.2. This library draws the graph. |
| `tom-select/` | Tom Select. This gives the box that selects a node. |
| `bindings/` | `utils.js`, which `pyvis` writes. |

## Why the files are in the repository and not on a CDN

The console is on a LAN. The box that hosts it has no route to the internet, and the machines
of the analysts may have none either. A `<script src="https://cdn...">` would give an empty
graph and no error message.

The files are also fixed at these versions. A CDN that gives a new major version would change
the graph without a commit.

## Do not edit these files

If a version must change, replace the full directory. `pyvis` writes the HTML that names
these paths, so the names must stay the same.

`lib/notes.txt` is a private note file. `.gitignore` excludes it.
