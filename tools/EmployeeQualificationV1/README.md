# Employee qualification request

Prepare one private review request for [EmployeeService #98](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/issues/98). The compiler reads the unmodified [#125 packet and HOLD](../EmployeeProtectedReceiptV2/README.md), applies the [#126 comparison](../EmployeeProtectedJoinV3/README.md) and describes seven jobs. It runs no command in the document. It accepts no grant, approval, event payload, credentials, executable path, runtime output or measured result. Every valid request has status **HOLD**.

## Compile for review

Use isolated Linux, Python 3.12 or 3.13, no network and no credentials. Independently verify the controller source and its external Git tree **before** invoking any code. Export the full clean 294-file tree with Git checkout line endings, including CRLF on both PowerShell files. Mount only the export at /controller, read-only and without Git metadata. Mount the exact 51-file input directory at /vault/inputs, the original HOLD at /vault/hold, the frozen retired ID list at /vault/retired.ids and the later exclusion array at /vault/later.json. Mount every input as a single-link regular file. Where original retained bytes have multiple links, prepare a separate byte-for-byte copy and verify its digest before mounting. Keep the output in separately owned private storage.

Supply the independently verified tree in the shell variable "tree". For literal binding supply the commit ID in "head" and its raw Git commit bytes from an independently verified checkout at /vault/controller.commit. The commit must be a direct child of f548c5b1d2d3f2d954b5b4babbb576fbd39a86af. The comparison checks the object bytes and their tree and parent. Repository provenance, review and trust require separate evidence. Omit both commit options for a tree-only proposal.

~~~sh
set -eu
cd /controller
set -- --packet /vault/inputs --hold /vault/hold \
  --retired /vault/retired.ids --later-exclusions /vault/later.json \
  --controller-tree "$tree" --controller-commit "$head" --controller-object /vault/controller.commit \
  --event push --branch main
python3 -IBS -Werror tools/EmployeeQualificationV1/request.py "$@"
python3 -IBS -Werror tools/EmployeeQualificationV1/test_request.py "$@"
python3 -IBS -Werror tools/EmployeeQualificationV1/test_runner.py /vault/inputs /vault/hold
~~~

Repeat with -O. The compiler emits one JSON object on standard output. "requestSha256" covers the compact sorted ASCII JSON representation of the enclosed "request", excluding the final LF. Any failure invalidates all output. The only reference pairs are push to main and pull_request to main, develop or staging. Select exactly one. A reference describes original obligations and supplies no actual trigger.

## What reviewers should check

* Keep the protected build pinned to e37f7fae012edb0e6c9fce8cfc0da945c44746a9. The earlier integration has the same tree and a different parent. Keep all three failed original jobs, five dependency conflicts and both original checks. If literal success on those exact jobs is mandatory, stop this route.
* The separate pagination parser needs its full 224-file predecessor and 88 inputs. Preserve a pristine parent, create a distinct owned disposable copy with room for the verifier's temporary sibling, and put only the exact protected build log and native output under its runner-focused directory. Preserve the parser's complete output. Compare the original source before and after, and keep the protected build and parser identities independently attributable.
* Preserve the exact SDK selector bytes and check actual loaded hosts. The native command settings describe original local peer selection. Keep genuine run identities independent. Bind hosted compiler evidence to a separate owned build output. Never put that output inside a single-TRX directory. Neither the 140-package reconstruction nor the 155-package local observation certifies a new restore.
* Keep the 25-minute limit including setup, termination grace, settlement, independent parsers, cleanup and upload. The two current metadata commands require distinct steps. At their proposed ceilings only 100 seconds remain for all supporting work and cleanup. Before acquisition and every operation, require measured remaining time to cover all remaining ceilings and separately bounded reserves. Refuse missing bounds or insufficient time. No retries or deadline extension.
* The plan preserves distinct historical and current subjects, all native phases, original control invocations, custody, refusal and recovery obligations. Never interpret original filters, command text, slots or paths as a shell program. A later independently reviewed implementation must bind all actual inputs, statuses, times, phase outputs, process identities, upload observations and recovery evidence.

## What remains on hold

Review whether equivalent evidence with the original failures preserved can satisfy #98, including the split parser view and the relevant trigger mapping. Before execution require independent review of the exact implementation, workflow, policy, checks, source and timing, current authoritative rule and security readback, renewed exclusions, separate attributable validation-only authorization and the actual admitted allocation. After any admitted run, require independent fresh evidence acceptance, applicable protected checks and a separate final owner decision on the exact policy digest and integration head. This tool implements none of those approvals and changes no protection, workflow, subject or policy.
