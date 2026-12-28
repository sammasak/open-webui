# MVP · Plan a visit once and use it from the note, map or agenda

**Product decision.** Can a trusted homelab user schedule a real visit in Open WebUI and come back later to find the place, time and reasoning without copying anything between apps? One person must be able to finish the entire flow. A collaborator can propose a different time while keeping personal commitments private.

[Roadmap #3](https://github.com/sammasak/open-webui/issues/3) · [Usage and decision rules](pilot.md) · [Synthetic scenario](move-visit.json) · [Wider design](../README.md)

## The demo

1. **Write.** Start a plan in a folder with a native note and a Canvas. Write “Meet in the square, meet here again for dinner.” Resolve the two visits to one saved pin. Leave ordinary prose alone.
2. **Arrange.** Keep the note beside the map and agenda. Move or resize each panel. Switch between the full trip and Sunday. On Sunday the same pin represents two different visits. Follow the morning mention to its agenda row. On a phone, use focused views and buttons.
3. **Try a change.** A sees a private clash at 11:00. Preview a move to 14:00, compare old and new, then cancel. Nothing is written. Preview again and propose. B can see the proposal without seeing the conflict, personal availability, local focus or draft. A solo owner can review and approve their own proposal.
4. **Agree.** B reviews destination, audience, local time and zone and approves once. A permitted local event is created for the first visit. The 18:00 visit remains untouched. Repeat the request and restart the service. There is still one link and one event for that visit.
5. **Come back.** Close the chat. Open the plan on another device. Follow the agenda back to the pin and the original explanation. Revoke A’s access and check open and reconnected clients. C never had access.

The [fixture](move-visit.json) is a three-day trip across the Madrid spring clock change. It uses synthetic coordinates and labels. Test hosts split the inputs before invoking any adapter. Each viewer receives only their own availability. Never serve the combined file from the app. A is an invited editor and B owns the plan with authority to write the selected shared local calendar. Test the solo flow on a separate private plan.

## Scope and order

Use the [coordinator’s sequence](https://github.com/sammasak/open-webui/issues/3#issuecomment-8151580978). R1 and R2 are the first pieces of W1. Work on one fork PR at a time into `homelab`. The table identifies the minimum evidence for this milestone. Partial delivery leaves the broader ticket open.

| Step | Evidence required for the MVP |
| --- | --- |
| [F1 #4](https://github.com/sammasak/open-webui/issues/4) · [PR #20](https://github.com/sammasak/open-webui/pull/20) | Reproducible base package and extension separation. Use the resulting Nix build as the baseline. |
| R1 · Rust rules | A pure `planner-core` projects the day, groups pins, previews the move and computes private overlaps. Test both the expected values and rejections before adding UI. |
| R2 · Browser and server | Package the same crate in a real browser worker and a native Python module. Compare normalized output with the independent fixture. Prove disabled and enabled Nix builds. |
| [W1 #9](https://github.com/sammasak/open-webui/issues/9) | Persist stable plan, place, visit, mention and revision IDs. Check each resource grant. Two plans can have the same title. The legacy name-based store stays isolated. |
| [W2 #10](https://github.com/sammasak/open-webui/issues/10) · [M1 #12](https://github.com/sammasak/open-webui/issues/12) | One versioned panel reference with a saved scope. A local Leaflet map with manual pins, day or trip selection and an accessible list. Unknown panel versions preserve the reference. |
| [C1 #13](https://github.com/sammasak/open-webui/issues/13) · [C2 #14](https://github.com/sammasak/open-webui/issues/14) | A personal week over the plan, single timed visits, private previews and a reviewed local write. Revalidate permission, freshness and revisions. Recover from retries and support a revision-checked undo. |
| [W3 #11](https://github.com/sammasak/open-webui/issues/11) · [M2 #16](https://github.com/sammasak/open-webui/issues/16) | Link an existing note to a visit. Verify zero remote egress for the local workflow. Leave the external tool unregistered. |
| [S1 #15](https://github.com/sammasak/open-webui/issues/15) · [W4 #18](https://github.com/sammasak/open-webui/issues/18) | Prove separation with synthetic accounts, including revocation, then repeat the critical path at phone and desktop sizes. |
| U1 · Measurement · V1 · Release proof | Test the private local counts and scorer, then run one integrated release rehearsal. Collect real usage only after the release decision. |

**Deferred under the wider roadmap.** AI drafting, external search or routing, CalDAV writes, arbitrary formulas or plugins, independent offline editing and sync, recurrence editing, full task management, complete upstream settings coverage and a separate Rust frontend. A missing feed is unknown. A local map remains usable with manually saved coordinates and an explicit fallback when the map layer is unavailable. Leave existing service access rules in force.

## Engineering decisions

**What to borrow.** [Embark](https://www.inkandswitch.com/embark/) links human-readable mentions to multiple views. [Patchwork Breadboard](https://www.inkandswitch.com/patchwork/notebook/breadboard/) makes it possible to see which document a tool is showing. [Patchwork change review](https://www.inkandswitch.com/patchwork/notebook/2024-version-control/07/) motivates a visible before-and-after comparison. This MVP saves a view kind and a plan or day reference, previews one change at a time and uses the existing Canvas session for collaboration.

**Rust.** Use a locked Cargo workspace with `planner-core`, `planner-web` via [wasm-bindgen in a worker](https://wasm-bindgen.github.io/wasm-bindgen/examples/wasm-in-web-worker.html) and `planner-python` via [PyO3](https://pyo3.rs/main/module). Keep the core deterministic. Supply the snapshot, stable IDs, scope, time zone and freshness. Represent instants as UTC strings and revision tokens losslessly at the JS boundary. Use half-open intervals, identical zone data, integer coordinates and stable tie-breaking. Keep personal availability out of shared command types. Validate operations again in FastAPI with trusted actor and current records.

**State.** Plan records own identity and draft order. The linked local event owns committed time. Notes own prose and references. Yjs owns shared panel geometry. [Canvas currently publishes selected IDs](https://github.com/sammasak/open-webui/blob/2e95d84475b867bc56fe3a1d3377870b9c53dde8/src/lib/components/canvas/CanvasBoard.svelte#L426-L459), which [model context can read](https://github.com/sammasak/open-webui/blob/2e95d84475b867bc56fe3a1d3377870b9c53dde8/backend/open_webui/utils/canvases.py#L1300-L1315). Keep focus inside a panel in a separate per-viewer store. Discard outdated worker replies and clear private state on account change or loss of access.

**Calendar.** The current [insert helper commits internally](https://github.com/sammasak/open-webui/blob/2e95d84475b867bc56fe3a1d3377870b9c53dde8/backend/open_webui/models/calendar.py#L518-L550), even when passed a session. The [create route](https://github.com/sammasak/open-webui/blob/2e95d84475b867bc56fe3a1d3377870b9c53dde8/backend/open_webui/routers/calendar.py#L516-L535) can write to CalDAV. Check for an explicitly local calendar before invoking any writer. Preserve native validations. Commit the visit link, event and operation receipt atomically using a transaction-aware helper or prove recovery with a durable reservation and a stable unique event identity. A retry of the same authorized operation returns the original receipt. Reject a changed payload, stale approval or lost permission without another write. A manually deleted event stays deleted.

**Nix.** The [source filter in PR #20](https://github.com/sammasak/open-webui/blob/36f0105fad1ac8a14f61e43198e51bc9d0d1b345/nix/source.nix) excludes extensions, while [PATCHES.md](https://github.com/sammasak/open-webui/blob/2e95d84475b867bc56fe3a1d3377870b9c53dde8/PATCHES.md) currently describes standalone tool servers. Package the pure library separately under `extensions/planning/`, document this new library category and keep Open WebUI imports in host adapters. Compose the matching assets and Python module only in the enabled package. Preserve the upstream delta check. Never bypass it by moving changes into build scripts.

Coordinate with [#6](https://github.com/sammasak/open-webui/issues/6) on a single module namespace. The proposed minimal interface is shown below. Serving assets, enabling the local calendar workflow and turning off external calls must require no admin UI steps.

```nix
services.open-webui.declarative = {
  enable = true;
  planning = {
    enable = true;
    maps.enable = true;
    maps.allowExternalRequests = false;
    metrics.enable = false;
  };
};
```

## Preflight

Use synthetic users and data. A release candidate must pass all checks. No production access, user invitations or deployment is part of the proof.

- [ ] **Parity.** Both compiled adapters match the fixture and the three error codes. Reject extra fields, invalid intervals and stale approvals. A disabled or version-mismatched engine preserves readable notes and prevents unsafe writes.
- [ ] **Usability.** Complete the solo path and shared scenario at 360 and 1280 CSS pixels without a drag-only action. Exercise two browser contexts. Capture cold load and warm preview latency for 30 moves on a named device or emulator and report median and p95. Measure compressed Wasm size.
- [ ] **Integrity.** Double click, concurrent approvals, dropped response and process interruption leave one event and one link. Cancel writes nothing. Reopening after direct calendar edits shows the current time. A stale undo cannot overwrite a newer edit.
- [ ] **Isolation.** Zero unauthorized reads or writes. Zero private marker values in shared payloads, Yjs snapshots, exports, logs, metrics or assistant context. Keep an authorized direct grant independent of a revoked folder grant.
- [ ] **Operations.** Enabled and disabled builds boot offline. Zero admin configuration clicks, external map requests, inference calls or outbound calendar writes in the demo. Demonstrate rollback and restoration with the same plan intact.
- [ ] **Evaluation.** Run the [pilot tests](test_score.py) with synthetic counts. Verify optional diagnostics emit only aggregates and the default collects nothing new. A release proof can finish before the real pilot starts. A product decision requires the [day 35 review](pilot.md).

Attach exact revisions, commands, observed counts, first failing step and sanitized evidence. Keep real usage private. The fixture and scorer are planning aids. A passing scorer test does not demonstrate that the application works.
