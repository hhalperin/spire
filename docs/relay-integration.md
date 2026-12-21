# Relay integration proposal

**Status** Proposed. No runtime changes, model calls or new permissions.

**Player** An AI agent builds the project. The owner supplies the product goal,
constraints and acceptance criteria, reviews working increments and decides
whether to ship. A person can still play the current game.

## What counts as winning?

A project wins when an independent evaluator can reproduce its required user
journeys from a clean checkout at the proposed revision. A deployment is a
separate, explicitly authorized action. Track correctness, cost, elapsed time
and human interventions. A short run that produces a broken app loses.

Start with a small CSV editor. Given an empty workspace, the agent must build
an app that imports a file, edits a quoted cell, survives reload and exports a
file that an independent parser round-trips. The owner supplies browser and
storage constraints. Freeze acceptance fixtures outside the worker workspace.
Include commas, embedded quotes, newlines, an empty field and malformed input.

| Game element | Project meaning | Evidence |
| --- | --- | --- |
| Run | One objective with a fixed budget and requirements revision | Versioned project brief |
| Map | Dependency graph of deliverable milestones | Import precedes edit, persistence and export depend on edit |
| Room | One observable behavior | Reproduce a failing round-trip case |
| Card | A permitted work proposal | Run a specific check, inspect evidence or request an edit |
| Reward | A reusable capability demonstrated during the work | Verified fixture or approved skill reference |
| Boss | Integration across milestones | Clean browser journey plus independent parse |

Keep the seeded map for normal play. In project mode, seed only equivalent
choices. Required work cannot disappear because of a random roll. The agent
can propose a new dependency or a missing capability. Changes to the owner's
definition of done require approval. A missing card must never force busywork.

## Keep authority separate from play

Today `scripts/run.py` increments progress in `cmd_play`. `cmd_clear` uses
that meter and supports a CLI force option. `cmd_acceptance` records a
verdict separately. A recorded decision proves that a field exists. Neither
the save nor that field can attest to working software.

In an opt-in agent run use the following sequence.

1. **Observe.** Expose objectives, legal actions, current revision, failed
   checks and remaining limits through a compact machine-readable view.
2. **Propose.** The agent names the room, card, intended artifact, expected
   outcome and a unique action ID. Validate authority, prerequisites, costs
   and current revision before any tool runs.
3. **Perform.** A host adapter executes one approved operation in an isolated
   workspace. Keep credentials and acceptance fixtures outside the checkout.
4. **Verify.** A separate evaluator records the actual outcome against the
   candidate revision, including untracked changes, test inputs and environment.
   A red test can verify a reproduction milestone. It cannot verify the fix.
5. **Settle.** Record cost even on failure. Award verified progress once.
   Invalidate dependent checks after relevant changes. Advance only when all
   required predicates hold. Stale, missing, forced and self-reported results
   cannot clear a project milestone. Replan after each observation.

One writer per run. Keep the save in the target project and authoritative
receipts in an evaluator-owned store outside the editable checkout. Pin the
selection of checks before execution. Never execute a command supplied by a
card or a decision file. Require separate approval for external mutations.
Pre-authorize only bounded actions. On failure preserve the last good state.

## Integration boundaries

| Component | Proposed change |
| --- | --- |
| Python engine | Add an opt-in project ruleset with legal actions and evidence predicates. Keep the existing save format and default play behavior compatible. |
| Rust MCP server | Keep protocol and presentation stateless. Expose agent actions explicitly when authorized, independent of whether the host renders the app. Today `tools_for(has_app)` hides some play verbs from the model. |
| Client | Show the owner the current milestone, working preview, evidence, blocked decisions and budget. Keep routine card play out of the chat. |
| Relay | Rank eligible investigation continuations. Never award progress or write the deck. |
| Host adapter | Own permissions, workspace leases, cost receipts, dispatch and cancellation. No SDK dependency in the game scripts. |

## First integration slice — read-only shadow decisions

Begin at a failed export check. A QA checkpoint contains a minimal reproduction.
A sibling has a parser trace. The current branch includes an unsuccessful fix.
Which evidence should the agent inspect next? Run the existing route as usual.
Score alternatives offline without contacting another worker, warming a cache,
editing files, changing prompts or affecting player rewards.

Proposed fixture interface (illustrative IDs, synthetic money in microdollars).
The fixture is a redacted observation. The planner resolves opaque references
through an authorized local fixture store.

```json
{
  "schema": 1,
  "objective": "csv-editor",
  "room": "quoted-export",
  "revision": "fixture-v3",
  "family": "export-investigation",
  "permission_epoch": 7,
  "checkpoint": "current-4",
  "event": "verification_failed",
  "evidence": ["roundtrip-3"],
  "remaining_usd_micros": 160000,
  "held_usd_micros": 0
}
```

- Store a single replay parent per complete exchange, with separate evidence
  links. No cut may split a tool request from its response. A fork references
  messages only. It cannot restore files, revive permissions or rerun tools.
- Filter by current authority, family, source versions and environment before
  scoring. Try valid ancestors of stale tips. Keep distinct evidence types,
  the safe baseline and a fresh brief. Defer if no affordable route remains.
- Compare the baseline, cheapest eligible next call and a two-decision policy.
  For each first action, average over possible bills and verification results.
  For each observed open outcome, choose the best affordable follow-up using
  remaining funds and observed delay. Average over hidden cache hits before
  choosing. Count verified success once. Charge every attempt, check, planner
  cost and delay once. Preserve continuation costs at a truncated horizon.
- Price the exact rendered request with versioned rates. Count reads, new
  writes, ordinary input and output separately. A shared prefix is a possible
  hit. Only a usage receipt confirms it. Include future savings in subsequent
  bills. Reserve the worst bill plus required checks and an affordable fallback.
- Output action ID, candidate exclusions, quote version, expected spend,
  worst-case hold, probability of verified success, policy version and reason.
  Omit inaccessible labels and raw content. Store the record outside the prompt.

## Build order and stop conditions

1. **Offline replay.** Add a synthetic CSV fixture, a stdlib exporter that
   consumes sanitized observations, and an offline scorer outside the engine.
   Assert byte-identical saves and worker prompts with shadow mode on and off.
   Test stale tips, revoked access, missing prices, duplicate events and cache
   expiry. Check that the same short delay can select replay after a cheap
   first bill and rebuild after an expensive one. No feasible action means defer.
2. **Agent vertical slice.** Build the CSV editor from a blank fixture in an
   isolated evaluation environment. Use the project rules above and a fixed
   worker. Confirm fabricated progress, edited tests, stale receipts and duplicate
   callbacks cannot win. Demonstrate a clean end-to-end run and a failing control.
3. **Paired evaluation.** Run the same pinned tasks under a plain coding agent,
   Spire with fixed routing, greedy routing and two-step Relay. Hold models,
   tools, budgets and wall-clock caps equal. Separate cache namespaces. Report
   total spend divided by verified successes, pass rate, p95 duration and owner
   interventions. Include failures, cancellations and timeouts. With zero
   successes the policy fails. Shadow traces alone cannot prove savings.
4. **Bounded live routing only after review.** Revalidate authority and versions
   at dispatch. Atomically reserve cost and assign once. Reconcile unknown
   bills before retry. Use the approved baseline on uncertainty or timeout.
   Stop on unauthorized disclosure, unintended mutation or a budget breach.
5. **Later experiments.** Compare pooled budgets alone against worker migration,
   then selective inheritance and parallel investigations. Keep forks isolated
   and fence stale writes. Require evidence that each improves verified outcomes
   after transfer overhead before introducing autonomous swarms.

The first decision for maintainers is whether an independently verified run
produces a better project per dollar than the same model with ordinary tools.
If game mechanics add cost without improving outcomes, keep the useful checks
and simplify the rules.
