# Shared planning and declarative NixOS configuration

[Design and research](README.md) · [Settings inventory](settings-v0.14.3.json)

Start with **F1** and **W1**. The first demonstration should connect a shared trip, a private scheduling conflict and a decision by two people. A third account has no access. Keep the manual experience usable without an inference service.

Each task should include the tested revision, a reproducible check or browser sequence, the observed result and a negative test. Use synthetic data. Base feature work on `homelab`. Keep `main` aligned with upstream.

## Work list

- [ ] [F1 · Keep the fork small and build it with Nix](#f1)
- [ ] [N1 · Generate a versioned settings registry and a coverage report](#n1)
- [ ] [N2 · Expose typed settings and runtime credentials without starting a second unit](#n2)
- [ ] [N3 · Enforce declared policy before configuration mutations](#n3)
- [ ] [N4 · Reconcile shared resources and close the admin coverage gap](#n4)
- [ ] [W1 · Represent a plan as a folder, a primary note and linked records](#w1)
- [ ] [W2 · Extend the native Canvas with a planning panel](#w2)
- [ ] [W3 · Keep itinerary prose and place mentions linked](#w3)
- [ ] [M1 · Show a scoped map with saved places and manual pins](#m1)
- [ ] [C1 · Show a personal week and a shared agenda without leaking calendar details](#c1)
- [ ] [C2 · Commit a reviewed time once and support safe undo](#c2)
- [ ] [S1 · Prove shared editing, isolation and revocation](#s1)
- [ ] [M2 · Make search, tiles and routes independently configurable](#m2)
- [ ] [A1 · Let a local assistant propose and apply selected changes](#a1)
- [ ] [W4 · Make the shared plan usable on a phone](#w4)
- [ ] [F2 · Measure fork drift and rehearse a release update](#f2)

## F1

**Keep the fork small and build it with Nix**

Ready to start.

Add a reusable package, flake outputs and a checks entry point on `homelab`. Package the Python backend and npm frontend with pinned offline assets. Leave `main` as the upstream mirror. Record patches, preserve branding and include the license.

Check `pyproject.toml`, `package-lock.json`, the frontend asset step and the standalone dependency set in [the maps PR](https://github.com/sammasak/open-webui/pull/1). An extension should be selectable at build time without enabling any endpoint for end users.

- [ ] Build the package and launch a fresh instance with network fetches disabled at runtime. Serve frontend assets, import the backend and report the pinned version.
- [ ] Prove a no-extension build works. Verify an explicit package-specific unfree opt-in. Include the revision, build command and diff against the matching upstream tag.

## N1

**Generate a versioned settings registry and a coverage report**

Depends on [F1](#f1).

Extract registered defaults and environment reads from the pinned source. Reconcile them against admin forms, API schemas, database resources and startup-only switches. Record the type, default or source, scope, secret handling, write paths and owning option for every setting.

Use `backend/open_webui/config.py` and `env.py` at `dd63cdd` as a baseline. The 1,042 literal environment names include aliases and process controls. The 490 entries in `DEFAULT_CONFIG` include nested settings such as `user.permissions`. Audit both scopes separately.

- [ ] Reproduce 490 distinct registry keys for v0.14.3. Review the ten entries with no statically traced environment name. Expand nested permissions and flag aliases, ambiguity and unit conversions.
- [ ] CI reports drift for a seeded addition, removal and type change. Keep an explicit gap list. Do not equate discovered keys with configurable settings.

## N2

**Expose typed settings and runtime credentials without starting a second unit**

Depends on [N1](#n1).

Add a pure renderer and a module that augments the existing service namespace. Cover typed feature switches, nested permissions, connections, provider selectors and startup options. Prefer generated declarations only where the mapping is unambiguous. Ship an example and option documentation.

Extend the [existing nixpkgs module](https://github.com/NixOS/nixpkgs/blob/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6/nixos/modules/services/misc/open-webui.nix) under `services.open-webui.declarative`. Reuse `package` and `environmentFile` as appropriate. Reject secret values that would become readable in store outputs.

- [ ] Evaluate valid and invalid fixtures. Reject unknown names, incompatible switches, inline secrets and conflicting definitions. Trace synthetic credentials only to protected runtime inputs.
- [ ] Build a VM on an empty state directory and verify effective features before any admin login. Repeat on existing state and roll back. Assert a single running service.

## N3

**Enforce declared policy before configuration mutations**

Depends on [N1](#n1).

Begin with tool sandbox, execution engine and authentication policy. Reject changes to a managed key at the shared write layer and before any route-specific side effects. Add a read-only reason to the UI. Include app startup, admin forms, bulk import, delete and reset in the test matrix.

`backend/open_webui/models/config.py` updates `Config.DEFAULTS` for non-persistent writes. An environment flag alone leaves a session with changed policy until restart. Check `routers/auths.py`, `routers/configs.py`, side effects that happen before `Config.upsert` and secondary write paths.

- [ ] Send a real authenticated change and a mixed write. Both fail with a clear managed-setting error. Verify unchanged effective values, database, caches and sessions immediately and after restart.
- [ ] Test unchanged echoes and user-owned settings. No secret values in returned errors. Repeat across every managed scalar and object before claiming full coverage.

## N4

**Reconcile shared resources and close the admin coverage gap**

Depends on [N2](#n2), [N3](#n3).

Add stable external IDs for declaratively owned models, presets, tool connections, role defaults and other instance resources identified by N1. Use supported application services, not ad hoc SQL writes against a live database. Define import, collision, rename, retirement and rollback behavior.

Use ownership markers and non-secret keys for reconciliation. Provide a dry run. Existing user records that collide with managed IDs must require an explicit adoption or rename. Keep maintenance actions separate from persistent options.

- [ ] Apply a fixture twice with zero second-run changes. Rename one entry without duplication, remove one managed item safely and preserve a user-owned item with the same display name.
- [ ] Prove zero uncovered instance settings across the reviewed UI and API inventory before marking complete. Run a clean ordinary-user journey with zero admin session requests.

## W1

**Represent a plan as a folder, a primary note and linked records**

Ready to start.

Define plan, place, visit, ordered stop, panel reference and proposal schemas with stable IDs and revisions. Use native resources for notes, tasks, Canvas and events. Add permission-checked read and change operations plus a migration fixture.

The [initial maps store](https://github.com/sammasak/open-webui/blob/7b38b91d774dc263613579981d9169ea4d070a71/extensions/maps/open_webui_maps/osm.py) keys trips by normalized name. If that store exists, preserve an export and require an explicit owner and destination for import. Never infer ownership from a name or expose an unassigned trip. Keep the legacy tool isolated until requests carry verified identity.

- [ ] Two plans with the same name stay independent. The same place supports two visits. Rename, reopen after restart and remove the originating chat without losing the plan.
- [ ] Owner, invited reader, editor and outsider fixtures enforce access on each operation. Cover a stale revision and duplicate command. Persist no private calendar material in the shared document.

## W2

**Extend the native Canvas with a planning panel**

Depends on [W1](#w1).

Add one small, versioned reference type and a build-time renderer registry for approved planning panels. Reuse Svelte Flow and the native Yjs session. Update validation, reference resolution, UI dispatch, export and disabled-mode fallback.

Start at `src/lib/components/canvas/{CanvasBoard.svelte,elements.ts,session.ts}`, `src/lib/apis/canvases/index.ts` and `backend/open_webui/utils/canvases.py`. Keep UI hooks narrow. Preserve the standalone boundary of the map server in [PR 1](https://github.com/sammasak/open-webui/pull/1).

- [ ] Open the same board in two browsers. Move, resize and reconnect panels. Positions converge. Local selection, zoom, private overlays and calendar data never enter shared updates.
- [ ] An unknown panel is safe and preserves its reference across upgrade and rollback. Old canvases still open. Verify the feature-off package and report the upstream-owned line count.

## W3

**Keep itinerary prose and place mentions linked**

Depends on [W1](#w1), [W2](#w2).

Use the native note editor. Allow a user to turn text into a linked place or visit and add a reference to an existing task. Preserve unstructured text. Selecting a mention focuses the matching planning item and vice versa.

Use the native Notes session and a stable mention ID. Treat typed text as ordinary prose until the user resolves a match. Keep travel decisions readable without the map provider or model.

- [ ] Rename a place once and see its linked label change without duplicating text or rewriting unrelated prose. Deleting a mention preserves the place. Deleting a place leaves a repairable reference.
- [ ] Keep the reason for a decision readable after a chat is deleted. A reader without access receives no private title, snippet or target details.

## M1

**Show a scoped map with saved places and manual pins**

Depends on [W2](#w2).

Render Leaflet lazily from the existing dependency. Use a licensed local test basemap and three saved stops. Support add pin, confirm a coordinate correction, reorder, select by day and highlight linked visits. Offer an equivalent keyboard list.

Reuse [the map result contract](https://github.com/sammasak/open-webui/blob/7b38b91d774dc263613579981d9169ea4d070a71/extensions/maps/open_webui_maps/server.py) from [PR 1](https://github.com/sammasak/open-webui/pull/1). Add an explicit action to save an authorized preview to a plan. Reopen the result from the plan without calling a model or resending the full itinerary. Manual pin creation must work without the chat server.

- [ ] Operate with no model or external requests. Switching day updates the pins. Dragging the panel keeps coordinates intact. Panning inside the focused map leaves the board still.
- [ ] After a restart, order and IDs match the note. Show attribution and an explicit fallback when the map layer is unavailable. Omit unverified travel times.

## C1

**Show a personal week and a shared agenda without leaking calendar details**

Depends on [W2](#w2).

Use native Calendar reads and folder tasks. Build a per-viewer week that overlays private commitments on shared visits. Let visitors suggest a time by drag or button. Record proposals without committing events.

The folder, board, note, calendar and task each have relevant grants. Resolve every referenced item per viewer and keep the private overlay out of shared Yjs state, preview images and shared undo history.

- [ ] Account A sees a synthetic private overlap. Account B sees the shared proposal only. C cannot open the plan. Inspect API payloads, sockets, logs, exported views and model context for a synthetic canary.
- [ ] Test all-day and timed visits, recurring exceptions, stale feeds and both Europe/Stockholm clock changes. Unknown availability cannot appear as confirmed free time.

## C2

**Commit a reviewed time once and support safe undo**

Depends on [C1](#c1).

Show a diff with destination calendar, audience and time zone. Recheck authorization, current revision and availability. Commit to an approved local calendar with a unique event link, an idempotency key and a recoverable failure path. Keep read-only subscriptions immutable.

`backend/open_webui/routers/calendar.py` distinguishes subscribed iCal from writable CalDAV. Use the existing event API and permit only the chosen local calendar. Check for failures between creating the event and persisting the link.

- [ ] A double click, retry and timeout after a successful write yield exactly one linked event. The note, map and agenda agree. Cancellation writes nothing. Editing the event directly refreshes the other views.
- [ ] A competing edit or revoked permission invalidates approval. An undo checks the latest revision. No automatic recreation after manual deletion. Verify no outbound calendar writes.

## S1

**Prove shared editing, isolation and revocation**

Depends on [W2](#w2), [W3](#w3), [M1](#m1), [C2](#c2).

Exercise three ordinary identities with separate private plans. Grant B read, then edit, then revoke. Cover direct grants, inherited folder grants, moved resources, cached previews, search, attachments, exports and live sockets. Report admin exceptions explicitly.

Use ordinary, non-admin users. Include the `get_itinerary` path from [PR 1](https://github.com/sammasak/open-webui/pull/1), same-name plans, a live board during revocation, per-grant inheritance and a user retaining a separately granted note after losing folder access.

- [ ] Two editors converge on the same board and shared decision. C sees no data through copied links. Removed access is rechecked on open and reconnected clients. List any remaining independent grants.
- [ ] A shared export excludes private events, calendar source identifiers, drafts and private notes. Verify logout and account switching. State what cannot be recalled after lawful prior access.

## M2

**Make search, tiles and routes independently configurable**

Depends on [M1](#m1), [N2](#n2).

Add typed providers with a local-only mode and optional approved endpoints. Use scoped lookup, explicit disambiguation, mode-aware routes, attribution, bounded caching, timeouts and rate limits. Keep provider credentials server-side. Do not key data by itinerary title.

[PR 1](https://github.com/sammasak/open-webui/pull/1) currently sets the tile host, geocoder and route service in code. Verify actual requests against the [OSM tile rules](https://operations.osmfoundation.org/policies/tiles/), [Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/) and [routing provider policy](https://routing.openstreetmap.de/about.html). Keep public services off by default. Never use public Nominatim for autocomplete. Test both the embedded preview and native board, including browser referrer requirements.

- [ ] A fixture server records only allowed query fields. Prove zero remote requests by default. Test disabled, throttled, missing route, ambiguous and stale responses. No hidden fallback or keystroke requests to public search services.
- [ ] On a representative regional extract, report storage, peak memory and route latency. Compare to the approved hosted mode including what leaves the instance. Use a mode-correct route and label its source.

## A1

**Let a local assistant propose and apply selected changes**

Depends on [W3](#w3), [C2](#c2), [M2](#m2), [S1](#s1).

Expose a small set of typed actions to the local model. Derive identity from the authenticated session, scope reads to a permitted selection and authorize each operation server-side. Use the same change API as the UI. An inline chat preview can add a result to the plan.

Preserve [PR 2](https://github.com/sammasak/open-webui/pull/2)’s behavior where native tool calling can operate with broad built-ins disabled. A shared document or tool result cannot authorize a write. Approval is bound to the person, destination, selected changes and revision.

- [ ] Ask for a rainy-day alternative. Review the diff, accept only one independent change, reject the rest and undo. Refuse stale proposals, replay and attempts to broaden access. A tool cannot approve its own proposal.
- [ ] Model-off mode still supports manual creation, map, schedule, sharing and undo. Measure actual model invocations separately from tool calls. Target one tool call for one simple map lookup. No hosted model fallback.

## W4

**Make the shared plan usable on a phone**

Depends on [W3](#w3), [M1](#m1), [C2](#c2).

Add a focused agenda with jump-to-place, open-note and change-time actions on small screens. Preserve desktop spatial layout. Keep a keyboard path for each drag gesture.

Test on a touch-sized viewport with large text and at desktop width. The focused agenda, selected map stop and note mention should carry the same visit ID. Changing a viewer's focus must leave the shared layout unchanged.

- [ ] At 360 px and 1280 px, open a plan, check a task, inspect a pin, suggest a time and reopen it. No horizontal page overflow or drag-only step.
- [ ] Stale and offline states are visible. A missed connection never creates a duplicate event. Confirm zero inference requests in the manual flow.

## F2

**Measure fork drift and rehearse a release update**

Depends on [F1](#f1), [W2](#w2), [N3](#n3).

Keep features in extension-owned files. Maintain `PATCHES.md` with owner, reason and removal condition for each upstream touch. Separate optional extension changes from unrelated compatibility fixes.

Inspect [the patch inventory from PR 1](https://github.com/sammasak/open-webui/blob/7b38b91d774dc263613579981d9169ea4d070a71/PATCHES.md) and [PR 2](https://github.com/sammasak/open-webui/pull/2). Keep the sync proof in a scratch checkout. Record a reproducible procedure without moving any live branch or starting a deployment.

- [ ] In a disposable checkout, replay against a distinct upstream release, build both modes and run registry, Canvas and permission fixtures. Report merge conflicts, modified upstream files and changed lines.
- [ ] Aim below 50 changed lines in upstream-owned files as a review signal. Explain unavoidable changes. Never skip access controls or tests to reach it. Exercise rollback to the prior pin and retain user state.
