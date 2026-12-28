# Patches on homelab

`main` mirrors open-webui/open-webui and only fast-forwards. `homelab` is a release tag of upstream plus the commits below, merged forward from `main` at each sync, never rebased.

## Commits touching upstream files

| Commit | Files | Lines | Purpose | Offered upstream |
|---|---|---|---|---|
| native function calling keeps folder files, model knowledge and forced web search | `backend/open_webui/utils/middleware.py` (3 lines) | 3 | when a model has builtin tools off, the three RAG paths that upstream gates on `function_calling == 'legacy'` also run under native function calling, as `not use_builtin_tools` | owner's call, not offered |

## New files only

| Path | Purpose | Offered upstream |
|---|---|---|
| `extensions/maps` | MCP server with an MCP App: place search, routes and a saved itinerary on an OpenStreetMap map in the chat | owner's call, not offered |
| `PATCHES.md` | this list | no |

Extensions are standalone services registered as tool servers; they import nothing from `open_webui`.
