# Individual Employee control observations

The batch comparison uses the existing `Call`, five-field control proof and `Process`. It retains the original command semantics and distinguishes named output from a count. It does not obtain evidence, launch a program, authenticate a run, approve trigger equivalence or issue a receipt. A comparison cannot change HOLD.

## Measured inputs

Use `compare_invocations(call, proof, named, *, original=None, executable=None)` only with separately collected observations. Each `Invocation` takes the following values.

| Field | Meaning |
|---|---|
| `process` | Existing `compare_v1.Process` with the independently captured identity and timezone-aware start and end |
| `command` | Exact measured argument tuple, including the launcher |
| `modules` | Measured repository-relative path to original module bytes, including imported cases |
| `stdout`, `stderr` | Separate unmodified byte streams |
| `stdout_sha256`, `stderr_sha256` | Independent digest observations for both streams, including the empty stream |
| `exit_code` | Measured integer exit |

The caller must independently bind all fields to the same process, step, environment, working directory, execution source and interpreter. Deriving the digests only from the supplied streams or selecting filenames only from the expected declaration map gives no independent provenance. Source bytes are parsed as syntax trees. The reader never imports a supplied test module.

The proof retains `callSha256`, `modules`, `invocationSha256`, `exit` and `cases`. The invocation identity in that proof must identify the process that produced the individual names. The reader checks the observed entry point, all declaring module digests, original class and method declarations, exact printed outcomes, stream selection, successful footer and process identity. The two address and signature suites can print identical names. The same declaration suffix is therefore insufficient to establish the script that ran. Pagination reports on stdout. The other retained unittest reports use stderr.

| Control | Original command result | Individual observation |
|---|---|---|
| Direct metadata, address and signature scripts | Dot count | A distinct later invocation of the same command with `-v` |
| Standalone dependency discovery | Dot count | A distinct later invocation with `-v`. Supply the measured absolute value of the original wrapper’s `sys.executable` as `executable` for both calls. |
| Both pagination invocations | Names | Each original process separately |
| Both historical servicing tests in each lane | Names | Each original process separately |

Pass the count observation in `original` only for the first two rows. The verbose companion supplies names for its own invocation. It cannot identify results inside a dot-only run. No comparator decides whether that pair satisfies the original platform requirement.

## Batch comparison

Map v3 binds one record in `controls` per original slot. Keep the named proof in `member`. The fields `step`, `invocationSha256` and `observationSha256` describe the named invocation. For a verbose companion, `original` holds those three fields for the earlier count-only invocation. For a named original it must be JSON null.

Each job supplies two separate inventories with exactly those slot keys.

* `Evidence.control_invocations` contains one `compare_v1.Control(named, original, executable)` per slot. Use independently collected `Invocation` values. Only standalone discovery takes the observed interpreter argument. Use no original argument for a named original.
* `Evidence.control_processes` contains a tuple of separately recorded `Process` values per slot, in chronological order. A named original has one entry. A count-only script has two, starting with the count observation.

The original event, source, lane, toolchain and workflow definition are part of the job context. In `invocation_digest`, each control adds its own step, declaration fingerprint and role (`count-only`, `verbose-companion` or `named-original`). Preserve the process identity, UTC start and end in ISO format to six fractional digits, exact argument array, module digests, integer exit and both stream digests. Hash the canonical JSON with SHA-256. Independently pin each observation in the map. A digest recomputed solely from the report under examination cannot establish custody.

`join_control` checks the raw transcripts and compares every activity to the corresponding process record and mapped digest. Both commands must run in the declared successful steps before the native test, in order. The first start and last end determine the interval of a slot. Every process identity must be unique across jobs, including parsers. No batch check establishes that a companion command is an approved substitute for an original observation.

## Local transcript comparison

`compare_control(call, proof, named, *, original=None, source=None)` is separate. Its `Observation(process, record, stdout, stderr, modules)` contains the exact previously recorded wrapper JSON. The caller supplies the independent process digest and interval. Pass the expected `(view, commit)` pair as `source` for direct and discovery records. The six servicing records have no such fields. Preserve their separate source and environment records.

The local result always has `local_only=True`. The launch label `python3-reference` describes the discovery arguments in the local experiment. The original dependency wrapper used `sys.executable` and a reconstructed history directory. A local wrapper process cannot establish a child image, runtime imports, actual platform event or independent step boundary. Never reclassify local records as externally observed processes.

## Reproduce the portable regressions

Use the same read-only inputs as the existing comparison, plus the separately retained local transcripts and an independently retained SHA-256 of their `SHA256SUMS`. The transcript root contains the original `pinned-a`, `pinned-push`, `current-a` and `servicing-b` directories. The tests project only individual reference rows from those recorded outputs in memory. They create no successful application run, controller result or qualification proof.

```sh
python3 -IB -W error tools/EmployeeProtectedJoinV3/test_unittest_output.py "$packet" "$hold" "$transcripts" "$index_sha256"
python3 -IOB -W error tools/EmployeeProtectedJoinV3/test_unittest_output.py "$packet" "$hold" "$transcripts" "$index_sha256"
```

## Repeated source discovery in the original #118 layout

A completed path through the four #118 jobs would also run the original
26-test dependency discovery inside source verification. Keep this comparison
separate from the trigger map, its standalone discovery and its verbose
companion. The original repeated calls print only aggregate results. They
cannot supply named results or replace any other check.

`projection_slots(plan)` lists the 49 expected calls for this reference
layout. Prefix each key below with its lane and a slash. Preserve order
within each lane. Do not project this schedule onto another workflow.

| Original step | Call keys in order |
| --- | --- |
| 7 | `controls/source`, `controls/application`, `controls/clean-source`, `controls/lane-source` |
| 8 | `integration-test/positive` |
| 11 through 14 | `guard/pre-sdk`, `guard/restore`, `guard/build`, `guard/audit` |
| 15 | `guard/test-reader` in metadata only, then `guard/test-candidate` in every lane |
| 16 and 17 | `guard/final`, `verify/source` |

Use `compare_projection_discoveries(hold, method, observations, *, collection_sha256,
expected_sha256, executables, reserved)` with the original #125 inputs,
one raw `Invocation` per key, the absolute observed interpreter for each
lane and a frozen set of other process identity digests. Supply every other
control and parser identity in that set. Preserve independent records of
processes, steps, working directories, source, launchers and environment.
The caller must authenticate these associations and the collection digest.

For each key, use the existing `invocation_digest` with the standalone
dependency declaration, the context fields `collectionSha256`, `draft`
(the original #118 head) and `slot` (the full key), the original step number,
role `count-only` and the observed invocation. Independently retain the
SHA-256 of the canonical object mapping each key to that digest as
`expected_sha256`. Recomputing both sides from local observations can
only check consistency. A matching comparison returns HOLD, zero named
results and no authority. The comparison creates no executions, restores
no missing observations and makes no deadline or equivalence decision.
