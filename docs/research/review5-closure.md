# Review5 closure evidence

Campaign: `EmuKey/backend/.research-local/evidence/EmuKey_Review5_Closure_20261114`.
Read `analysis/evidence-validation.json` and the adjacent ZIP verification file for final acceptance; the campaign manifest records initialization only. Provisional analyses under `regression/` are checkpoints, not extra experimental repetitions.

On-chain issuance in the active runner and HTTP fixtures now derives license expiry from the observed block timestamp plus the existing policy duration. It rechecks the head before sending and records structured clock skew. Token deadlines retain the existing service-clock formula. This change does not establish an interprocess clock bound or change at-check semantics.

E02C uses independent bounded monotonic probe schedules for old-token and refresh cohorts, on the generator's host and event loop. Missed slots remain explicit observations. Background goodput excludes probe traffic. Runtime and generator provenance are frozen before formal measurements; offline analysis can evolve separately and is archived with checksums.

The original validation ZIP remains immutable. Review5 retains its failures, a transaction-level license-expiry audit, old E02 token lifetime and probe-resolution reanalysis, a separate 24-revocation E02C design, regression logs, and Vietnamese paper-update guidance. Event/poll/request completion timestamps do not establish atomic write order; ambiguous attribution and missing historical request-path instrumentation remain explicit limitations.

The packaged `README_REPRODUCE.md` gives offline commands. Never reset the lab volumes or reuse the formal profile under changed source/chain provenance. Do not merge E02's 800 ms token profile with E02C's 12 s profile.
