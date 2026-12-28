# Patches on homelab

`main` mirrors open-webui/open-webui and only fast-forwards. `homelab` is a release tag of upstream plus the commits below, merged forward from `main` at each sync, never rebased.

## Commits touching upstream files

None.

## New files only

| Path | Purpose | Offered upstream |
|---|---|---|
| `extensions/maps` | MCP server with an MCP App: place search, routes and a saved itinerary on an OpenStreetMap map in the chat | owner's call, not offered |
| `PATCHES.md` | this list | no |

Extensions are standalone services registered as tool servers; they import nothing from `open_webui`.
