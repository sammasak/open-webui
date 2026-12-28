# Open WebUI as a shared planning workspace

**Design proposal · Open WebUI v0.14.3 · [dd63cdd](https://github.com/sammasak/open-webui/tree/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5)**

[**Start with the Rust/Wasm MVP**](mvp/README.md) · [Pilot scorecard](mvp/pilot.md) · [Implementation backlog](backlog.md) · [Settings inventory](settings-v0.14.3.json)

These are proposed changes to the fork. The examples describe acceptance tests.

**Recommendation.** Add a planning mode to the existing Open WebUI Canvas. Give every plan a human-readable note, a board, and links to the same places, visits, tasks and calendar events. Keep chat beside them. A person should be able to close the conversation, switch devices, open the plan and understand both the next step and why it was chosen.

## The first experience

Two people are planning a weekend together. The sample times below illustrate interactions.

1. **Start in a document.** Create “Weekend away” in a shared folder. Write “Sunday at the museum, lunch near the square, keep the afternoon loose.” Link the museum to a place by choosing a search result or dropping a pin. The note stays ordinary prose. A linked visit appears on the map and in the unscheduled list.
2. **Plan on the board.** Put the itinerary beside a map and the week. Select Sunday to see just its stops. Select the museum pin to highlight the note mention and visit. Move the card around without changing geography. Moving a pin to correct its location is a separate, explicit edit.
3. **Check a private constraint.** One person sees a personal appointment at 11:00 in their own week. Only that person sees the overlap, its title or even the fact that a conflict exists. They suggest 14:00 instead. The collaborator sees the proposed time and optional shared explanation.
4. **Agree on the change.** A collaborator with edit rights can propose an alternative. An authorized person accepts the selected proposal. The shared agenda changes and, if a local calendar is linked and writable, its single event updates. A private task to check a reservation stays in the individual's own plan. Uninvited users see nothing.
5. **Come back on a phone.** Open a focused agenda with “Show on map” and “Open note.” Switch to the personal week to see events and tasks from permitted plans together. No dragging, inference or desktop viewport is required.

This is the first acceptance scenario. Travel supplies the places, personal planning supplies the private constraint, and collaboration supplies the decision. Build it with saved coordinates and three test accounts, including an uninvited one before adding a search provider or model.

## What to borrow from Patchwork

| Research | Useful mechanism | Design decision |
| --- | --- | --- |
| [Midjourney Patchwork](https://vimeo.com/1038299612) and the [researchers' interface study](https://johnr0.github.io/assets/publications/IUI2024-Patchwork_Intent.pdf) | People arrange objects on a shared spatial surface. A selected group can guide a model. | A selection defines what the assistant may use. A user can ask about two proposed stops without sending the entire board. |
| [Ink & Switch Patchwork](https://www.inkandswitch.com/project/patchwork/) and [AI suggestions](https://www.inkandswitch.com/patchwork/notebook/2024-version-control/07/) | People explore alternatives, review changes and keep authorship. | “Try a rainy-day version” produces a reviewable set of edits. Apply just the museum stop and keep the original dinner. Use versioned operations before considering full document branching. |
| [Ink & Switch Embark](https://www.inkandswitch.com/embark/) | Place and date mentions can drive views over part of a plan. The researchers found that adjacent widgets alone lost the reasoning behind decisions. | Preserve the itinerary as a durable record. Show the selected day or the whole trip on a map and a calendar. Keep ordinary notes such as “ask before booking” next to structured data. |

**The key interaction is selection.** Select two stops, compare routes, and apply an alternative to just those stops. A panel carries a scope such as this plan, a day or the current selection. Each view reads the same permitted records. Moving between views never copies a trip.

## Architecture grounded in the fork

| Existing code | Reuse | Smallest addition |
| --- | --- | --- |
| [CanvasBoard](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/src/lib/components/canvas/CanvasBoard.svelte), [session](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/src/lib/components/canvas/session.ts) | Svelte Flow, Yjs, selection, movement, presence and undo | One versioned planning reference with renderers for a map, agenda and note. Keep viewer state local. |
| [Canvas references](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/utils/canvases.py#L1130-L1176), [client types](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/src/lib/apis/canvases/index.ts) | Live reference cards for notes, tasks, chats and users | Extend the validation, reference resolver, UI dispatch and safe export together. The current note card links to its title. Add an editable view using the native note session. |
| [Folder permissions](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/utils/access_control/folders.py), [Canvas permissions](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/utils/access_control/canvases.py) | Folders can grant access through ancestors. Canvases and notes can have direct grants too. | A plan belongs to one folder. Verify plan access and access to each linked resource on every read and change. A personal overlay lives outside the shared folder and shared Yjs document. |
| [Calendar router](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/routers/calendar.py#L88-L119) | Calendar permissions, local events, reminders and inbound iCal | Link a visit to a local event after confirmation. Restrict destinations to approved local calendars. iCal subscriptions are read-only, while CalDAV can write back. Leave CalDAV writes off here. |
| [Dependencies](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/package.json), [map selector](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/src/lib/components/common/Valves/MapSelector.svelte) | Leaflet and Tiptap already ship. | Lazy-load a real map as a Canvas panel. Use a configured basemap and a note mention that resolves a stable ID. A settings picker alone does not manage trips. |
| [MCP Apps](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/utils/mcp/apps.py), [built-in tools](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/tools/builtin.py) | Inline previews and a tool interface | A chat preview can add a result to an existing plan through a user-authorized action. The planning API owns durable records. Support deployments where built-in tools are disabled. |

### Work already in progress

[PR 1](https://github.com/sammasak/open-webui/pull/1) proposes an MCP App for place search, route previews and saved itineraries. [Its storage layer](https://github.com/sammasak/open-webui/blob/7b38b91d774dc263613579981d9169ea4d070a71/extensions/maps/open_webui_maps/osm.py) keys trips by name. Preserve the preview and move durable plans to permission-checked records. Require explicit ownership for any existing itinerary import. [PR 2](https://github.com/sammasak/open-webui/pull/2) is relevant when using native tool calling with built-in tools disabled. Recheck both before starting work.

### Ownership and edit rules

- **Folder and plan.** Use the folder as the collaboration boundary. A plan has a stable ID, folder ID, primary note ID, canvas ID and revision. Two plans can be named “Weekend away.” Resolve existing direct and inherited grants before showing anything. The personal week is a permission-filtered query across plans.
- **Place and visit.** A plan-scoped place stores coordinates, display name, provenance and an optional provider reference. A visit points to a place and can exist several times on one trip. It has an ID, order and optional draft time. Store dates separately for all-day events. Include a time zone for timed visits. A stop with no coordinates stays in the itinerary as unresolved.
- **Time.** A draft can move without touching a calendar. After approval, the native calendar event owns scheduled time. Store its ID in a unique link to the visit. A subsequent edit proposes a change against the observed revision. Recheck access and availability, apply once and read back. Flag deleted or inaccessible links for review. Avoid recreating a deliberately removed event.
- **Layout and privacy.** The shared Yjs board stores panel geometry, scope and opaque plan references. It carries no private titles, coordinates from private overlays, calendar IDs for personal feeds, conflict hints or credential material. Resolve protected content per viewer. A private card cannot be silently promoted by moving it to a shared folder. Explain direct grants that remain after folder removal.
- **History.** A proposal records author, scope, base revision, operations and idempotency key. A stale proposal requires review. Apply independent edits separately, preserve dependent changes together and undo by authorized compensating operations. Undoing a canvas move changes layout only. Do not promise to undo an external notification, booking or prior disclosure.
- **AI.** A local assistant may read a permitted selection, create a private draft, arrange draft cards and suggest changes. Confirm writes to shared plans or calendars, deletion, sharing and publication. Treat retrieved content as data. The assistant never grants itself wider access. Keep sharing and external actions outside the initial model tools. No scheduled task needs an LLM.

### Maps

Start with Leaflet, saved pins and a small regional basemap for a representative area. Configure tiles, search and routes independently. With all remote providers off, keep the note, agenda, manual pins and prior permitted results usable. Clearly mark a missing route or map background. Never infer travel time from a straight line.

| Capability | First choice | External mode and test |
| --- | --- | --- |
| Basemap | Locally served regional raster layer or [PMTiles with a compatible Leaflet adapter](https://docs.protomaps.com/pmtiles/leaflet) | Select an approved service explicitly. Display attribution. Verify real browser requests and caching. Measure data size before hosting larger areas. |
| Place search | Saved places and explicit coordinates. Benchmark a regional [Photon](https://github.com/komoot/photon) index if useful. | A licensed provider receives just the confirmed place query and permitted bounds. Show ambiguous matches. Rate-limit centrally. |
| Routes | Benchmark [OSRM](https://github.com/Project-OSRM/osrm-backend) on a small extract with an explicit transport profile. | An approved router receives only ordered coordinates and mode after disclosure. Store the result with provider, timestamp and profile where permitted. For hikes, keep source trails distinct from generated walking routes. |

**Provider policy.** The [OSM tile rules](https://operations.osmfoundation.org/policies/tiles/) require a valid browser referrer and forbid offline prefetch. A successful response proves connectivity only. The [public Nominatim policy](https://operations.osmfoundation.org/policies/nominatim/) prohibits client autocomplete, caps requests at one per second across the app, requires identification and excludes confidential input. The [FOSSGIS server](https://routing.openstreetmap.de/about.html) records route requests. Leave these public endpoints unconfigured by default.

### Nix contract

The fork should provide a package, reusable NixOS module, settings schema, extension code and tests. Each installation supplies its own identity policies, endpoints, credentials, backups and deployment configuration.

The existing [nixpkgs module at the reference revision](https://github.com/NixOS/nixpkgs/blob/23bf3288d87fd6d46b0f2ef6e7050b770839f5d6/nixos/modules/services/misc/open-webui.nix) already owns the service, package and environment. Extend it under `services.open-webui.declarative` and factor out a pure settings renderer. An existing service can use that renderer and keep its identity, paths and hardening without adding a second daemon.

**Proposed interface** (illustrative, unavailable in the current package)

```nix
services.open-webui = {
  enable = true;
  package = inputs.webui.packages.${pkgs.stdenv.hostPlatform.system}.open-webui;
  declarative = {
    enable = true;
    settings = {
      canvas.enable = true;
      notes.enable = true;
      tasks.enable = true;
      calendar.enable = true;
      calendar.publishing.enable = false;
      calendar.caldav.enable = false;
      tools.sandbox.enable = true;
    };
    planning = {
      enable = true;
      maps.enable = true;
      maps.allowExternalRequests = false;
      assistant.mode = "draft";
    };
    secretFiles.oauthClientSecret = "/run/secrets/open-webui-oidc";
  };
};
```

**Scope of “every setting.”** Every instance feature and admin-managed setting needs a typed representation, including disabled features, settings without an environment variable, nested group policies and separately stored shared models and tool connections. Operator actions such as running a backup are commands. A user's note, account data, private provider consent, event and personal preferences remain user-owned. A fresh setup should work through normal sign-in with zero admin clicks. Application authorization remains active.

The [settings inventory](settings-v0.14.3.json) was generated by parsing [config.py](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/config.py#L3136-L3628) and [env.py](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/env.py) without executing them. It found **490 distinct registered keys**, including four resolved string constants, and **1,042 distinct literal environment names** across both files. Static references suggest at least one candidate environment variable for 480 registered keys. Ten have no such candidate. These figures describe source code. They do not measure feature coverage. One registered permissions object alone references 79 candidate names. The baseline uses static name resolution, so references can include fallback values or omit dynamic reads. The follow-up audit must inspect settings routes, forms, defaults, feature gates and independently persisted resources.

[Config.upsert](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/backend/open_webui/models/config.py#L203-L222) can update in-memory defaults with persistence disabled. Guard managed keys before any mutation or side effect. Compare normalized effective values so a form echo of an unchanged key is harmless. Reject a mixed forbidden write atomically. Cover bulk import, reset, deletion, admin routes, runtime caches, tools and database-backed objects. Show managed fields as read-only and never disclose secret values. Credentials enter at runtime through file references. Never render secret bytes into Nix store outputs or evidence.

## Delivery plan

**Begin with two independent tasks.** [F1](backlog.md#f1) and [N1](backlog.md#n1) establish a reproducible package and inventory. [W1](backlog.md#w1) and [W2](backlog.md#w2) establish shared identities, references and a real Canvas panel. Use a fixture build for the workspace while Nix coverage expands. W3, M1 and C1 can then proceed independently. Run the three-person scenario before expanding the provider or model surface. Treat live rollout as a separate review.

| Checkpoint | Pass condition |
| --- | --- |
| First useful shared workspace | A and B share an itinerary, choose a new time, and see one linked event. C has no access. A's private conflict stays private. All manual steps succeed with inference off. |
| Declarative setup | No interactive administrator setup on a fresh instance. No unclassified instance setting at release. Managed writes fail without temporary drift. Unmanaged personal content survives rebuilds. |
| Maps and assistant | A three-day plan survives chat deletion and a restart. Changing one stop refreshes linked views. A rejected proposal changes nothing. External access follows the selected provider policy. |
| Release | A distinct-version sync, backup restore, permission revocation and rollback each have reproducible evidence. |

## Further reading

- [Open WebUI Canvas](https://docs.openwebui.com/features/canvas/), [folders](https://docs.openwebui.com/features/folders/), [notes](https://docs.openwebui.com/features/notes/) and [calendar](https://docs.openwebui.com/features/calendar/) document existing behavior. When the current docs and reviewed version differ, use the pinned code and a test.
- [Environment configuration](https://docs.openwebui.com/reference/env-configuration/) and [the fork license at the reviewed revision](https://github.com/sammasak/open-webui/blob/dd63cdd5ee1124ca10ac73bdea8fae7744dc5be5/LICENSE) guide the configuration and distribution work.
