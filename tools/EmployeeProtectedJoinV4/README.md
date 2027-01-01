# Employee successor comparison

Use this offline reader to compare [#132](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/pull/132) with the retained [#98](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/issues/98) evidence. A match returns **HOLD** with every grant false. A mismatch raises `Invalid`. The result records consistency only. It cannot qualify a source, clear a check, approve trigger equivalence, authorize execution or certify a future landing.

| Role | Observed commit | Use |
|---|---|---|
| Frozen controls | `c0b3ae0a` | Original controls and dependency comparison |
| Protected parent | `e37f7fae` | Literal protected identity and the three preserved failures |
| Product | `171216e3` | Child of the protected parent, with its own stage-zero index |
| PR test merge | `0b358aa8` | Two parents, same tree as the product, four failed focused jobs |
| Controller base | `e4833620` | Original 71 tool files on [#126](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/pull/126), before this reader |

The unchanged V3 projection supplies the original control source. The parent of the product cannot serve as that control. The historical servicing calls retain their separate #112 inputs. The reader preserves the prior requests and their build profiles, checks the 58 frozen controls, 14 workflows and 88 ordered pagination bindings, and classifies the historical negative cases directly from their archived reports. The 156-version source graph is a local observation. The newer exporter belongs to the API and tests. ServiceDefaults retains the earlier version. The PR's ordinary run and both local attempts are excluded from replay.

## Inputs and tests

`compare(documents, *, product, tools)` accepts three maps from names to raw bytes. The product map contains exactly 277 Git blobs by repository path. The tools map contains the 71 extra paths from the controller base. The documents map uses the closed set in [compare.py](compare.py). Supply the original HOLD, method, both main-target requests, prior packet index and archives, successor index and records, five commit bodies, literal NUL-delimited `git ls-files --stage -v -z`, observed PR metadata, package archive and sorted exclusion batches. Keep those private inputs outside the repository. Neither input profile is a substitute for observing a fresh hosted checkout.

The tests read the retained private ZIP in memory. Its regular files have mode 100644 and the three prefixes `documents/`, `product/` and `tools/`. From the repository root on isolated Linux, set `packet` to this read-only fixture.

```sh
python3 -IBS -Werror tools/EmployeeProtectedJoinV4/test_compare.py "$packet"
python3 -IBSO -Werror tools/EmployeeProtectedJoinV4/test_compare.py "$packet"
```

Reconcile any later source, event or exclusion evidence through independent review. This comparison has no event subscription or execution path.
