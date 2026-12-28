# Do people come back to use their plans?

**All trusted homelab users · four weeks · seven more days to observe returns.** A single active planner is enough. These targets are proposed decision rules for a small pilot. They are hypotheses to test. No real usage has been measured. The [technical checks](README.md#preflight) must pass first. A working demo establishes readiness to test usefulness.

## What counts

Pick a local time zone and start date before day 1. Use four consecutive seven-day periods in that zone. Include everyday plans as well as trips. For each distinct real decision that needs a place, a time and some written context, count one opportunity across the household or group. A solo decision counts in full. Include every human account with access by day 28, including new arrivals. Exclude service, test and automation accounts. People without a real opportunity appear in the reach denominator only. Include decisions made entirely in other tools.

Assign each decision to the week it was settled anywhere or abandoned. Count decisions still open on day 28 as missed opportunities in week 4. Exclude work started before the pilot, training, scripted demonstrations, bots and test accounts. Count the same visit once across devices, people, proposals, edits, retries and weeks. A new trip to the same place can count separately. A broken or reversed commitment without a valid replacement cannot count as completed.

| Weekly count | Definition | What a drop reveals |
| --- | --- | --- |
| `opportunities` | All eligible decisions, including those handled elsewhere or abandoned. | Whether the group had enough real work to test the product. |
| `started` | Of those, how many were deliberately started or edited in the planner? | Whether people reached for the planner. |
| `completed` | Of those, how many ended with a connected note mention, map pin and exactly one approved local event, without manually copying the decision to another tool? | Whether the workspace replaced the manual handoff. |
| `reused` | Of those, how many were intentionally consulted or acted on by at least one planner following a link between two views **on a later local date within seven days of approval**? | Whether the plan remained useful. Background loads, accidental opens and same-day repeats never qualify. |
| `shared_opportunities` | Of all opportunities, how many needed coordination between at least two homelab users, even if they used another tool? | Whether there was any real demand for collaboration. |
| `joint_reuse` | Of these shared opportunities, how many also qualified as reused with at least two actual contributors? For example, one proposed and another approved or followed the agenda link to the pin later. | Whether the shared workflow helped. An invitation alone cannot qualify. |

Attribute reuse to the original decision week, even when the return is in a later week. Day 29 through day 35 only complete follow-up. At the end of each week, reconcile the six counts once across the group. Revisit outstanding returns once after seven days. Record zero for an observed absence and null for missing or immature data. No diary text, names, locations or timestamps go in the worksheet.

Record the following pilot-wide fields.

- `preflight_passed` is true only after the release checks pass on the tested build. False or unknown holds the pilot.
- `incidents` counts confirmed access leaks, lost approved changes, duplicate calendar events, unintended provider, inference or analytics requests, and unapproved writes. **Stop immediately** on discovery. Investigate privately before resuming.
- `homelab_users` counts all human users with access during the pilot. `opportunity_users` counts the subset involved in at least one eligible decision, including anyone who stayed in another tool. Report both counts.
- `active_by_day_7` counts opportunity users who independently linked, proposed or approved a real visit and found it from another view within seven days of first pilot access. Target all such users. This diagnoses onboarding without overriding later adoption.
- `repeat_users` counts distinct opportunity users who personally made a qualifying return for decisions from at least two different decision weeks. With one user this is 1 once two weeks qualify. Count people at the private review, without storing individual activity histories.
- `would_use_again` is the number answering yes to “Would you choose this workspace for your next comparable plan?” Ask every opportunity user independently on day 35. A missing reply makes the count unknown.

## Decision on day 35

Use these rules in order. Never infer a percentage from a zero denominator.

| Decision | Rule | Action |
| --- | --- | --- |
| STOP | Any incident | Pause, fix and repeat the affected safety checks. |
| HOLD | Preflight failed or unverified | Finish the technical proof. |
| INCOMPLETE | A necessary count is unknown or still maturing | Finish observation and obtain missing replies. |
| INSUFFICIENT | Fewer than four opportunities, fewer than three opportunity weeks or none in week 4 | Choose a fresh four-week period with enough planning work. Do not count this as rejection. |
| ADVANCE | All four targets below pass | Keep the workflow and consider the next capability. This does not authorize deployment. |
| ITERATE | Enough evidence, one or more targets missed | Fix the first weak step and repeat the pilot. |

1. **Repeat use.** At least one decision was reused in **3 of 4 decision weeks, including week 4**. Ten visits in a single week still earn just one week.
2. **Completion.** At least 75% of all opportunities were completed in the planner. Divide summed counts, including opportunities handled elsewhere.
3. **Breadth.** A strict majority of people with an opportunity returned across at least two decision weeks.
4. **Preference.** A strict majority of those with an opportunity would choose the workspace again.

**Solo example.** One person with a real opportunity must return across at least two decision weeks and vote yes. The three-week workspace target still applies. Report joint reuse / shared opportunities only when shared opportunities exist. Otherwise mark collaboration **N/A**. The multi-account isolation test stays mandatory even for a solo pilot.

Report raw counts with every ratio. Also inspect started / opportunities, completed / started and reused / completed. Low starts suggest a discovery or habit problem. High starts and low completion suggest workflow friction. Strong completion with few returns warrants testing how people find saved decisions. Good solo use with weak joint use points to sharing and review. Small-cohort results guide the next build. They cannot establish population demand.

## Score privately

From this directory with Python 3.10 or later, generate a blank worksheet outside the checkout. The sample is synthetic. Use a new private path for each pilot.

```sh
python3 -B -m unittest -v test_score
python3 -B score.py example.json
private_dir="$(mktemp -d "$HOME/planning-pilot.XXXXXXXX")"
python3 -B score.py --blank > "$private_dir/counts.json"
printf '%s\n' "$private_dir/counts.json"
```

Update that private JSON file as the pilot runs. Score it after follow-up with `python3 -B score.py "$private_dir/counts.json"`. The [scorer](score.py) accepts only the documented fields and writes its result to standard output. The exit code indicates valid input. Read the decision field for the outcome. Keep private inputs and outputs out of GitHub. Delete the worksheet after the decision unless participants agree to retain it.

[Example](example.json) — Six opportunities, five completed, three reused in weeks 1, 2 and 4, and one returning planner who votes yes yield ADVANCE. There were no shared opportunities. These are sample counts.

## Proposed local measurement support

Keep the diary for outside-tool choices and intentional returns. A server cannot reliably infer either from page loads. The optional helper below is work for the MVP. The scorer above works today.

- Default `services.open-webui.declarative.planning.metrics.enable` to false. Make aggregate reporting local and opt-in. No behavioral event stream or third-party analytics. Keep it separate from the operational health of Open WebUI.
- With the participating users’ agreement, use a read-only operator command to summarize existing receipts for a local time range. Count first successful linked visits once, retries separately if observable, and decisions where the proposer and approver differ. Emit a bounded set of totals. Mark unavailable counters unknown. These diagnostics cannot establish deliberate reuse or preference.
- A receipt query can use IDs for grouping inside the database. Never return them as metric labels, logs, traces or report fields. Exclude titles, calendar references, availability, conflict markers, note contents, geographic data, exact times, account IDs, access tokens and free text. Exclude test and service accounts from the pilot. If they cannot be separated, rely on the private worksheet.
- Prove disabled mode creates no measurement records or requests. Run a synthetic replay, revoke access, inject private marker text and inspect the output, logs, traces and browser traffic. No raw event export or new tracking table is needed.

This protocol adapts the [HEART goals-to-signals method](https://research.google/pubs/measuring-the-user-experience-on-a-large-scale-user-centered-metrics-for-web-applications/), [OpenTelemetry guidance on data minimization](https://opentelemetry.io/docs/security/handling-sensitive-data/) and [Prometheus guidance on label cardinality](https://prometheus.io/docs/practices/instrumentation/).
