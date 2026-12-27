# Employee focused receipt preflight

This offline review tool supports [EmployeeService #98](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/issues/98). It checks an immutable evidence packet and describes the historical .NET 10 and current .NET 11 work that would still need separate authorization. It has **no success or activation mode**.

The [original #124 comparison](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/pull/124) remains unchanged at `c3fadbe037c71fbf2b2ef30351f9cb48c924d5ed`. This tool reads its seven files as data. It checks the raw main commit and six Git trees, rechecks the prior 15 archive identities, and emits one canonical receipt with two proposed execution contracts. The [method](METHOD.md) explains their scope.

## Offline review

Use Python 3.11 or newer on isolated Linux. Mount this directory and the separately retained packet read-only, without network access or credentials. Use an empty writable temporary directory for disposable test copies. The packet consists of `index.json` and the 50 regular files it names. No Git checkout, SDK, scanner, package feed or service connection is needed. Do not regenerate the bindings from branch tips or provide substitute test results.

From this directory, with `packet` set to the directory containing the retained evidence, run the direct controls.

```sh
python3 -I -B test_preflight.py "$packet"
python3 -I -B -O test_preflight.py "$packet"
```

Both commands must complete with every case passing and zero skips. Use a writable temporary root outside the bundle and the evidence directory. This example prints the private output directory, requires each preflight to return exactly 2, and compares the complete receipts. It retains any refusal for inspection.

```sh
set -eu
umask 077
receipts=$(mktemp -d "${TMPDIR:-/tmp}/employee-review.XXXXXXXX")
printf 'Receipts in %s\n' "$receipts"

review_exit=0
python3 -I -B preflight.py "$packet" > "$receipts/review.json" || review_exit=$?
test "$review_exit" -eq 2

repeat_exit=0
python3 -I -B -O preflight.py "$packet" "$receipts/review.json" > "$receipts/repeat.json" || repeat_exit=$?
test "$repeat_exit" -eq 2
cmp "$receipts/review.json" "$receipts/repeat.json"
```

| Exit | Output | Meaning |
|---:|---|---|
| 2 | `HOLD` | All archived comparisons matched. Each new measurement, authorization and acceptance decision remains outstanding. |
| 1 | `INVALID` | Input, provenance, comparison or receipt failed. Preserve the refusal. |

Treat any other exit, missing or malformed output, or different receipts as an invalid comparison. Do not use a matching HOLD receipt to start CI or approve a release.

## Reproducibility and trust

The reviewed packet index SHA-256 is `7b5db0304d3b75571268d06c7cfa9c69063393270e105b27eb178dfe236e6e02`. It pins every input length and hash. The canonical execution projection SHA-256 is `75def5cc32952686156eeda623d871b00a4985a314bdf13c0b6045f5ac6958c3`. Its JSON uses sorted object keys, compact separators and ASCII escapes, without a trailing newline. The complete receipt includes a trailing newline and the reader digest.

Review the candidate tree, reader, contract and input custody independently before relying on those pins. A digest verifies bytes and cannot establish who authorized their use. This tool has no authority to update the source, dispatch a workflow, run a native phase, issue a grant, change protection or deploy. Any future measurement route needs separate review, a versioned controller outside the subject and independent authorization.
