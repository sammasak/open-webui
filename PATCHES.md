# Patches on homelab

`main` mirrors open-webui/open-webui and only fast-forwards. `homelab` is a release tag of upstream plus the commits below, merged forward from `main` at each sync, never rebased.

## Commits touching upstream files

| Commit | Files | Lines | Purpose | Offered upstream |
|---|---|---|---|---|
| native function calling keeps folder files, model knowledge and forced web search | `backend/open_webui/utils/middleware.py` (3 lines) | 3 | when a model has builtin tools off, the three RAG paths that upstream gates on `function_calling == 'legacy'` also run under native function calling, as `not use_builtin_tools` | owner's call, not offered |
| managed config keys skip the database and refuse runtime changes | `backend/open_webui/models/config.py` (20 lines), `backend/open_webui/utils/mfa.py` (1), `backend/open_webui/routers/configs.py` (1), `backend/open_webui/routers/retrieval.py` (7), `backend/open_webui/config.py` (2), `backend/open_webui/main.py` (4), `backend/open_webui/routers/auths.py` (2), `backend/open_webui/utils/router_models.py` (2) | 39 | `Config.persistent_enabled_for` returns false for keys listed in the JSON file named by `OPEN_WEBUI_MANAGED_CONFIG`, so those keys read their environment value on every start and on existing state, while unmanaged keys keep the database; `get_all` applies the same rule the oauth keys already used. `Config.upsert` calls `Config.refuse_managed` (in `utils/managed_config.py`) before any write: a payload that changes a managed key fails whole with 403 naming the keys, and an unchanged value passes. `update_mfa_config` (admin settings and import), the tool server route and the two retrieval routes call it before their own side effects. Reads of keys that live outside the database return copies, so a caller that edits a read value in place cannot change it without a write. The app's own housekeeping writes (legacy `config.json` import, closing signup after the first admin, tool server and router model migrations) pass `skip_managed=True`: the declared value wins and the write is dropped | owner's call, not offered |

## New files only

| Path | Purpose | Offered upstream |
|---|---|---|
| `extensions/maps` | MCP server with an MCP App: place search, routes and a saved itinerary on an OpenStreetMap map in the chat | owner's call, not offered |
| `flake.nix`, `flake.lock`, `nix/` | the Nix package (backend and frontend from this tree, offline assets pinned), `open-webui-maps`, and checks: offline launch, unfree opt-in by name, extension-free base package, upstream delta against `nix/upstream.nix` | owner's call, not offered |
| `nix/settings` | settings registry (N1): an AST read of `config.py` and `env.py` that lists every `DEFAULT_CONFIG` key with type, env names, default (the environment string), secret (string-like values with a credential name), alias, unit-conversion and unit-name hints, list separators, nested permission leaves, every literal environment name, and the gaps; `v<version>.json` is the reviewed baseline and the `settings-registry` check fails on drift | owner's call, not offered |
| `nix/declarative` | `services.open-webui.declarative` (N2): typed options generated from the registry for every key with one environment variable and an unambiguous type, secrets only as runtime files loaded with `LoadCredential`, the managed key list for the patch above, an example, fixtures and a VM test | owner's call, not offered |
| `backend/open_webui/utils/managed_config.py` | the managed key list and `refuse`, the check the row above hooks into `Config.upsert` | owner's call, not offered |
| `nix/managed` | N3 check: pytest against the real app in a subprocess, every declared key refused through import, admin forms and routes, echoes pass, restart and reset keep declared values, and a seeded copy without the guard must fail | owner's call, not offered |
| `PATCHES.md` | this list; `nix/checks.nix` `upstream-delta` fails when a changed upstream file is not named here, or when upstream-owned files carry more than 50 changed lines; added files are listed and counted but not limited | no |

Extensions are standalone services registered as tool servers; they import nothing from `open_webui`, and the base package contains none of them. Upstream branding and the licence files are kept; the package installs `LICENSE`, `LICENSE_NOTICE` and `LICENSE_HISTORY` under `share/doc/open-webui`.
