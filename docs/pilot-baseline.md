# Pilot baseline

[M0.02 in the implementation plan](implementation-plan.md#m0-validate-the-experience)

**Fixture exercise only.** The project owner requested local fixtures first. The following are synthetic assignments for rehearsal. Real teams, support contacts, current procedures and baseline measurements remain pending. No participant has been enrolled.

| Fixture team | Low-risk service | Support role | Procedure to rehearse |
| --- | --- | --- | --- |
| Fulfillment (outside Platform) | `orders-api` | Fulfillment maintainer | Stage the candidate, review the failed private probe, restore the dependency, retry and roll back. |
| Platform | `status-api` | Platform maintainer | Use a second team to check that another team's operation and release evidence stay private. |

## Measurement protocol

Use the existing delivery workflow first, then run the same task on the platform. Keep rehearsal runs separate from real pilot data. Start each clock from an independent observer's timestamp. Retain retries, failures and interventions. Record both attempts and completions. Use UTC timestamps and elapsed seconds. Missing data is never zero.

| Measure | Start | Stop | Real baseline |
| --- | --- | --- | --- |
| Staging | Engineer begins onboarding a prepared repository | First successful response from the verified staging URL with the intended commit | Pending |
| Diagnosis | Engineer first sees the failed operation | Correctly names the active release, failed probe and safe next action without coaching | Pending |
| Interventions | Start of each exercise | End of exercise. Count each distinct support action, who helped by role and why. | Pending |
| Recovery | Maintainer initiates rollback | Stable endpoint confirms both prior image and settings. Record warm and cold separately. | Pending |

For each run capture a pseudonymous participant, team, service, workflow, commit, scenario, start, end, elapsed time, result, interventions and evidence link. Record unavailable measurements and reasons. Compare against the [pilot targets](mvp.md#pilot-decision) only after real teams have confirmed their procedure and timing definitions. Synthetic clocks and browser test timing are not pilot results.
