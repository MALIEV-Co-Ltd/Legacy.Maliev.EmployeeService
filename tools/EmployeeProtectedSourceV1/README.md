# EmployeeService protected source check

This is the source-only part of [issue #98](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/issues/98). It examines the literal main commit `e37f7fae012edb0e6c9fce8cfc0da945c44746a9`. The [PR #118](https://github.com/MALIEV-Co-Ltd/Legacy.Maliev.EmployeeService/pull/118) head has the same tree and a different parent. Its original PR validator still requires the application candidate as parent. The protected source has parent `c0b3ae0a8eb91cdfa35173934cd26b18f6c22420`.

## Offline use

Use an isolated Linux workspace with Python 3.11+, Git, Bubblewrap and the retained private source packet. The launcher binds only the inputs it needs, read-only, with a private temporary directory and no network. Supply the packet root as the first argument. No Git checkout, SDK or workflow is started by the launcher.

- `sources/main` is the separate clean subject with its local Git objects. Keep the controller outside this checkout.
- `trees/` holds the five retained Git tree metadata files named in [profile.json](profile.json). They describe paths, blob IDs, sizes, modes and commit parents. Their exact SHA-256 digests are required. Do not substitute current branch tips or obtain additional source history.
- The direct tests also need the retained `sources/113` and `sources/118` checkouts for the two wrong-subject cases. The tests modify only disposable copies inside the sandbox.

```sh
check=tools/EmployeeProtectedSourceV1/offline.sh
bash "$check" "$packet" controls
bash "$check" "$packet"
```

The controls command must return 0 and report 12 passes with no skips. The comparison deliberately exits 2 with `HOLD` for an exact subject. It checks all 268 files and the Git index before and after projecting the 225 application paths. All 58 frozen controls, 37 reviewed policy files and six integration additions remain bound. The original projection names #113, which must stay distinct from the protected subject. Exit 1, incomplete output, missing inputs or any unrecognized outcome invalidate the comparison.

The [method](METHOD.md) describes the remaining required validation. The archived receipt reader is included unchanged for its pinned checkout functions. The launcher does not replay an old result as new execution. This check cannot satisfy either original workflow, determine live branch rules, authorize native validation or approve a release.
