# Employee focused evidence comparison

This is an offline supplement for [EmployeeService #98](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/issues/98). It keeps the [#124 source comparison](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/pull/124) and [#125 receipt preflight](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/pull/125) unchanged. It compares data already collected elsewhere. It has no workflow, runner, service client, credential input, approval mode or receipt writer.

A mismatch raises `ValueError`. A complete match still returns **HOLD** with no qualification, permission to execute or trigger equivalence decision. The prior archives lack the required per-case observations. No fresh result is included.

## Reproduce the offline checks

Use isolated Linux and Python 3.11 or later. Make the unchanged `tools/EmployeeProtectedReceiptV2` directory from #125 available alongside this directory. Keep both read-only, without a network or credentials. Use the exact private packet and the complete HOLD bytes from the [prior offline review](../EmployeeProtectedReceiptV2/README.md). Set `packet` to that directory and `hold` to the separate receipt file.

From the source root, run the behavior checks in both modes.

```sh
set -eu
python3 -I -B -W error tools/EmployeeProtectedJoinV3/test_compare_v1.py "$packet" "$hold"
python3 -I -B -O -W error tools/EmployeeProtectedJoinV3/test_compare_v1.py "$packet" "$hold"
```

Also run the [control transcript checks](CONTROL-OBSERVATIONS.md#reproduce-the-portable-regressions) against the separate original process records. Each command must pass with zero skips. The tests use declaration identities, real aggregate observations and archived denials. They never construct a successful execution.

## Compare the original triggers

`trigger_equivalence_v1.projection(hold, method)` binds the exact #125 HOLD bytes and its original `method.json`. `reference_calls` selects the original obligations by event and target branch. The reference event is independent of the transport that might eventually collect evidence.

| Original control call | Push to main | Pull request targeting main, develop or staging |
|---|---:|---:|
| Metadata, line 62 | 120 | 120 |
| Pagination in metadata, line 63 | 52 | 52 |
| Address, line 54 | 33 | 33 |
| Signature, line 172 | 33 | 33 |
| Separate pagination, line 51 | 0 | 52 |
| Total invocations | 238 | 290 |

There are 212 distinct declarations. Both metadata and pagination include the same 26 dependency cases. `additional_calls` keeps the standalone 26-case dependency invocation and the two historical servicing suites separate. Each of the three historical jobs needs four overlay cases and two dependency servicing cases. Native test totals remain separate.

Every current lane must have its projected suite. The metadata pagination call can move to the dedicated lane in a split review. A PR still needs both distinct pagination invocations with their original identities. Calls from a single original job collected in the same job retain their order. The checks preserve the evidence for a proposed split. They have no authority to decide whether a split satisfies a protected context.

## Data interface

Use `compare_v1.compare(hold, method, retired, *, later_exclusions, scope, scope_sha256, observations, route_limits)` only with independently collected private inputs. The first three arguments and `scope` are exact bytes. `retired` is the frozen identifier inventory for the available historical sessions. The 30 prior raw report hashes remain excluded, including the ten files whose bytes were unavailable. Supply any later raw, session and execution exclusions as a frozen set of SHA-256 values. Capture the digest of its sorted array using the prior preflight's canonical JSON.

The caller must authenticate the source, evidence and expected digest independently. The digest of a document supplied alongside that same document cannot establish its origin. Do not create substitute evidence from expected values.

| Input | Required comparison |
|---|---|
| `scope_sha256` | Independent SHA-256 for the exact post-run map bytes |
| `route_limits` | Separate `compare_v1.RouteLimits` containing the reviewed policy digest and a positive integer cap in seconds for each of the ten exact phase names |
| `scope` | Strict JSON with schema `employee-observation-map-v3`, `trigger` containing event and branch, `context` and `jobs` |
| `context` | Exact protected subject object, controller commit, policy, projection, execution and later exclusion digests as named in `check_scope` |
| `jobs` | Exact seven keys from `layout`. Each binds the workflow, run, attempt, job, displayed name, upload step, artifact ID and name, ZIP digest, complete member hash roster, controls and phases |
| `observations` | Same keys with one `Evidence` value per job. Include independent source bytes, observed run and job, PR association if applicable, action log projection, artifact metadata, raw ZIP, context, phase observations and process intervals |

The map's workflow binds ID, path, event, branch, head, PR number and base if applicable, source digest and reviewed definition. The observer supplies a separate digest of the canonical definition and the raw source digest alongside the context, trigger, lane, exact projected toolchain, run, attempt and job. An external reader must establish that the reviewed definition corresponds to the raw workflow. The comparison never interprets YAML, expressions, path filters or program text. It supports explicit branch lists, named direct steps and the reviewed lane matrices. Check all transport conditions separately. Keep the independent PR record even if the run has no linked PR entry.

`join_v1` compares the step roster, attempts, outcomes and time windows. Its upload projection retains only the job, run, unparsed count and timestamped digest, finalization, success and download observations. Preserve each action revision and its exact name rules. The archive member roster covers every file. Do not reuse a member for two measurements.

Map v3 requires [independent process observations](CONTROL-OBSERVATIONS.md#batch-comparison) for each command. Keep v1 and v2 evidence under its original version. A five-field proof alone does not identify the command or output stream. In particular, both address and signature can print identical names for all 33 cases.

Each control entry binds `step`, `member`, `invocationSha256`, `observationSha256` and `original`. A member records `callSha256` from the declaration fingerprint, observed `modules` with their file digests, independent invocation digest, integer exit and individual cases. Each case carries the unmodified reported `id`, the repository-relative declaring file as `source` and one `outcome`. Capture the declaring file independently of the expected case roster. The source must be listed in the measured module digest map. Preserve `__main__` for direct declarations in an entry script. The comparator derives a canonical ID only when the measured file is the exact declared script. Imported and discovery cases must retain their actual module. A test label without its declaring file is incomplete. Only exact declarations with success and zero exit match. Keep the original commands and count checks. An aggregate count alone cannot establish which cases ran.

Each phase binds native `step`, dedicated `trx` path, original parser `receipt` member, `parserStep` and `parserProcessSha256`. Supply the ten `phase_receiver.Observation` values with raw TRX, actual parser output, native exit, parser digest, roster digest, exact filter and independent native start and end. Each control and parser also requires a distinct `Process` with an observed identity digest and timezone-aware start and end. Compare the full measured intervals in UTC. Controls must finish before the first native phase starts. The parser follows its own native phase. Keep the original phase order for both native work and parser replay. A job can parse each report immediately or replay the reports in order after its tests. Parser processes must never overlap each other or a native phase. Each interval must resolve to a single successful command step before upload. The final parser must finish by the first recorded upload digest, even when both steps share a rounded second. This upper bound cannot establish the exact time when upload began.

## Native timeout declarations

The full comparison requires the observed first six command arguments in each `phase_receiver.Observation.timeout_prefix`. Supply a tuple of strings from the actual direct invocation. For example, `('timeout', '--signal=TERM', '--kill-after=15s', '180s', 'dotnet', 'test')` describes a three-minute limit. The duration must use positive whole seconds without leading zeros. The comparison never evaluates shell text.

For each phase the declared duration must fit both the original #125 source limit and the independently reviewed route cap. The route policy digest must match the execution context. Obtain the caps separately from the approved route and authenticate that mapping before using this comparison. A matching digest label cannot prove those values came from the reviewed policy. Neither a default 600-second cap nor a successor grant is included here.

The historical TRX and parser comparison remains available for earlier reports. It cannot establish a timeout from a short elapsed duration or the contents of a workflow. A complete comparison also checks the ten declarations and still returns HOLD. Preserve V3 map and parser receipts as received. Independently verify the whole command, invocation identity, outer deadlines, termination and actual exit before accepting evidence.

### Check the outer deadlines during source review

Use `phase_receiver.timeout_budget(hold, route_seconds, prefixes, job_minutes, placements)`
for a proposed layout. Supply the same ten validated timeout declarations and
reviewed caps as above. Map all seven track and lane names to positive integer
job limits in minutes. Map each full phase name to a pair of integers
`(step_number, step_minutes)`. Step numbers include GitHub's setup at 1.
Preserve the original order within each job. Phases sharing a step must agree
on its limit. Missing or inconsistent declarations raise `ValueError`.

Read both the job and its individual steps. `remainingSeconds` subtracts the
sum of sequential native test limits from the enclosing limit.
`afterGraceSeconds` also allows 15 seconds for termination per invocation.
A negative value shows how far the declared allowances extend past that
deadline. A positive value still has to cover any other work inside that
boundary. This calculation excludes restore, build, audit, guards, final
settlement, parsing and upload. It never infers elapsed time or execution.

For example, using the tighter earlier declarations, the current metadata
reader and candidate require up to 180 and 540 seconds. The earlier shared
11-minute step is short by 60 seconds before termination and 90 seconds with
both grace periods. Their original separate four- and ten-minute steps each
leave 45 seconds after grace.

The same 25-minute job shows 750 seconds after the native commands and
their grace periods. Reserving the earlier restore, build and audit limits
(180, 300 and 120 seconds), three further 15-second grace periods and five
seconds of final settlement leaves 100 seconds for all other work. Zero
leaves no room for guards. A sum of step ceilings is not an elapsed time.

These source comparisons do not change the workflow, establish a split or
extend any deadline. The result always remains HOLD. Verify actual process
boundaries and all non-test costs separately.

## Reported runtime

Within one report all cases must name the same absolute assembly path under `Legacy.Maliev.EmployeeService.Tests/bin/Release/<framework>/Legacy.Maliev.EmployeeService.Tests.dll`. The checkout root may vary between reports. VSTest storage must match that path ignoring case. Every result and any run notices must name the same nonempty host in `computerName`. The comparison does not infer a host from a display name or report filename. These checks establish consistency within the report only.

An SDK version selects build tools. The runtime that ran the tests can have a different patch version from the one bundled with that SDK. The reader checks the single xUnit VSTest adapter banner at the start of the TRX summary output. Both tracks use the reviewed x64 adapter from xunit.runner.visualstudio 3.1.4. Output from an individual case cannot establish the runtime for the session.

The summary permits one plain stdout stream and at most one plain stderr stream. Run notices may carry diagnostics, but cannot supply another adapter banner. The reader rejects nested stream content and nonblank text between summary elements.

| Track | SDK | Runtime in the isolated #125 projection | Runtime in the retained #125 test reports |
|---|---|---|---|
| Historical | 10.0.403 | 10.0.14 | 10.0.16 in five phases |
| Current | 11.0.100 | 11.0.0 | 11.0.1 in ten phases |

An archive inspection checks the adapter and runtime family. It can also compare the exact patch against an independently observed value. A fresh batch comparison always uses the pinned runtime from the corresponding #125 track. The original raw and execution identity exclusions still apply before the patch comparison. Preserve the historical reports and their actual versions. Neither patch differences nor a matching banner justify relabeling a prior run.

The banner reports what the adapter observed. It cannot independently prove the loaded runtime, host or compiler binary. Preserve the actual process observations and compare those separately with the reviewed toolchain, graph and signed inputs. A change to that projection requires its own review.

## Pagination proof

The pagination phase uses the original 13-field output of `verify()`. Preserve the real `focused-proof.json` as its `receipt` and include the exact build log as `build`. The original verifier searches `runner-focused` recursively. Put its single raw TRX in a dedicated child directory and keep the two other files in the parent. The remaining nine phases keep their previous receipt format.

Map v3 retains the two v2 fields on `current/pagination/candidate` only. The `build` field identifies the archive member and `githubSha` is the independently observed event SHA. For a pull request this can be the synthetic merge commit. Keep it separate from the controller head, the protected .NET 11 build source and the predecessor used by the source verifier. Preserve maps from earlier comparisons under their original version. Changing the version on an older map cannot reconstruct missing observations.

Supply `phase_receiver.FocusedInputs` with the exact original manifest bytes, complete build log and a separately captured origin record. The fields compared by `focused_origin` bind the run, attempt, job, event and source revisions, execution context, parser process and source, manifest, build, raw TRX and full report. An archive digest supplied by the archive itself cannot establish these facts.

The comparator checks all 49 case identities, the strict summary, run ID, event and behavior revisions, build result and the original exclusions. Two older integrations stored a reduced phase object and explicitly recorded that the original focused gate had not passed. Keep those records as historical observations. They cannot supply a full receipt, even if the 49 individual cases match.

## Time and case identity

Compare every native TRX instant in UTC at 100 ns precision. A .NET offset may be at most 14 hours from UTC. Observed process times keep their original value and precision. They must contain the entire native interval, including the final tick. A microsecond observation ending one tick before the report finishes fails. Compare elapsed times in UTC even across a backward local clock change.

GitHub job timestamps identify whole seconds. A short process contained in the shared second of adjacent steps is ambiguous. Preserve the original observations and refuse that placement. Review any new source of independently authenticated step boundaries separately. Padding a duration or assigning the nearest step would manufacture precision.

Direct Python entry points may report a local declaration under `__main__`. Bind it to the actual launch file, its digest, class and method. Two different files can declare the same class and method. Keep imports bound to their declaring files, including repeated dependency cases. Record one result per method and retain any subtest failure or skip. A source hash, dot stream, summary count or process exit cannot identify every completed method.

## Remaining evidence

Keep [the original method](../EmployeeProtectedReceiptV2/METHOD.md), earlier failures, security checks, historical source and servicing evidence, separate integration and policy controls, checkout comparisons and cleanup requirements intact. This library does not verify an allocation, authenticated controller, source checkout, actual SDK installation, fresh package graph, audit, scanner result or owner decision. Preserving the recorded identities cannot supply those proofs. Review any proposed collector, route, evidence source and trigger equivalence separately before validation.
