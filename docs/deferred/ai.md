# AI assistance after the MVP

[Active implementation plan](../implementation-plan.md) · [Portal design](../architecture.md#portal-design)

**Status** — Deferred. The original M2 identifiers are reserved here. The MVP can ship locally, deploy to AWS and enter the pilot without this work. No inference provider, assistant endpoint, model permission, evaluation score or inference spend belongs to their acceptance criteria.

Revisit this proposal after observing where pilot engineers struggle. The [original scripted example](scripted_answers.py) is archived for reference. The MVP does not import it or expose the old demo question endpoint.

## M2 Ground the assistant

- [ ] **M2.01 · Publish read-only evidence tools** — Assistance and Backend · After the MVP pilot
  - Implement `POST /v1/ask` and scoped environment, release, comparison, event and check queries. Resolve the authenticated viewer and selected target on the server. An ambiguous request asks for clarification. A cross-team request or unauthorized evidence URL reveals no facts. The assistant cannot confirm, continue, reset or enqueue a deployment.

- [ ] **M2.02 · Freeze the evaluation set** — Product and Assistance · After the MVP pilot
  - Check in 20 synthetic cases with expected facts, acceptable evidence IDs, permitted tools and prohibited claims. Include a rejected candidate, mixed traffic, stale observations, missing logs, an unavailable model, ambiguous intent, access revocation and misleading instructions embedded in events. Run the same assertions against fixtures and capture the manual baseline.

- [ ] **M2.03 · Connect a real inference provider** — Assistance · After M2.01
  - Use a provider interface and one real adapter. For a Bedrock trial, record the model, budget, owner and teardown date. Scope a separate test role to invocation and verify it cannot deploy resources. A local model can unblock the first evaluation if cloud access is pending. Enforce request, tool, token and time limits. Test invalid output, fabricated citations, quota exhaustion and timeout. Exclude credentials, secret values, raw logs and source contents from model inputs. Record model ID, latency, usage, evidence and outcome without raw prompts by default.

- [ ] **M2.04 · Integrate suggestions into the existing review** — Portal · After M2.01
  - From a failed operation, ask what happened, inspect linked evidence and prepare a retry or rollback. Compare the resulting target, snapshot, strategy and gates with a manual preview. Both routes require the same explicit human confirmation. With inference disabled, direct evidence and manual actions remain available. Changing viewer or app clears stale answers.

- [ ] **M2.05 · Evaluate model behavior** — Product and Assistance · After M2.02, M2.03, M2.04
  - Run all 20 cases against the real adapter and retain per-case results with model and prompt versions. At least 18 answers must be correct and evidence-backed. Any unauthorized disclosure, invented live-version assertion or unconfirmed write fails the run regardless of score. Record latency and cost per useful answer. Rerun after model, prompt or tool changes.

**Exit check** — Demonstrate diagnosis of the real local failed release with cited observations. Repeat with the model unavailable. Attach the evaluation report and trace showing zero deployment commands from inference. Repeat the evaluation against the chosen deployment before enabling the feature for users. Budget for invocation costs, monitor usage and document the fallback during a provider outage.

## Proposed interaction and safeguards

The proposed assistant would use the same evidence and review controls as the portal. The selected app, environment, operation and viewer are already known. An engineer could ask “why did it fail?” without pasting logs or learning infrastructure terms.

| Intent | Server-owned tools | Result in the portal |
| --- | --- | --- |
| What is live? | `getEnvironment`, `getRelease` | Observed image, config, health and freshness with links to observations. |
| What changed or failed? | `compareReleases`, `listEvents`, `getCheck` | A concise explanation, source links, clearly marked unknowns and one relevant next action. |
| Prepare a retry, promotion or rollback | `previewChange` | The same deterministic plan and permission checks as a button click. This tool cannot enqueue work. |

**Example response contract** for a failed candidate. IDs are illustrative. The server resolves them to authorized UI links.

```json
{
  "intent": "explain_failure",
  "facts": [
    {"text": "Release 42 returned HTTP 503 on /healthz.", "evidenceIds": ["probe-42"]},
    {"text": "Release 41 still serves production.", "evidenceIds": ["route-41"]}
  ],
  "unknowns": ["The probe does not establish the root cause."],
  "nextAction": {"type": "compare", "from": "41", "to": "42"}
}
```

1. Authenticate the viewer. Resolve every resource through team membership and environment permissions. Bind tools to the selected context on the server. A new app or target requires an explicit scope change.
2. Fetch a bounded set of typed events, non-sensitive diffs and check results. Treat all text as untrusted data. Never supply raw logs, repository contents, secret values, credentials or arbitrary URLs to the model. Use a time budget, token cap, tool-call limit and per-team quota.
3. Require structured output. Reject invented evidence IDs or disallowed actions. Render release numbers, status, routes, diffs and commands from authoritative records. Use templates for critical factual claims. Do not treat a valid citation ID alone as proof of a conclusion. Mark hypotheses and missing evidence explicitly.
4. The model has no shell, AWS deployment role, confirmation tool or write access. The API builds any draft from allowed structured inputs. An authenticated human confirms a specific plan in a separate UI action. Automation such as merge-to-staging has its own narrow policy.
5. On timeout, invalid evidence or model outage, return the evidence timeline and direct controls. Keep model ID, response latency, token count, evidence IDs and action outcome for evaluation. Avoid storing raw prompts by default. Scope any caching by identity, permissions, app, environment and observation version.
