# EmployeeService .NET 11: proposed v3 source successor

**Review-only. Does not authorize SDK, native execution, runtime qualification, merge, or deployment.** Separate from source repository until an independent reviewer accepts exact code and manifest pins.

Predecessor `c0b3ae0a8eb91cdfa35173934cd26b18f6c22420`, candidate `55e10faa2004d34baa12270eab44f61923fb68b7`.

- `metadata-v3.json`: 224 exact candidate Git blob, byte-count, mode, SHA-256 rows; 14 exact predecessor/candidate transformations and archived predecessor files; links pagination manifest by SHA256.
- `pagination-v3.json`: 88 historical selected source rows with candidate bindings and prior manifest hash.
- `reviewed_pins.py`: proposed independent review pins, deliberately not an authority.
- `employee_net11_successor_v3.py`: requires exact full candidate source set, forbids symlinks/hardlinks and unsafe paths, accepts two exact historical CRLF checkout representations only, reconstructs the prior source in an owned temporary directory, executes its original unchanged 26 dependency custody controls.
- `test_employee_net11_successor_v3.py`: 12 positive and adversarial controls, all passed locally.
- `build_packet.py`: deterministic authoring/reproduction with the exact two Git commits; never use regenerated arbitrary pins as an approval.

Run from a parent folder containing a clean detached candidate checkout named `employee-net11-candidate-0934`:

```bash
python3 -B employee-net11-successor-v3-0934/employee_net11_successor_v3.py employee-net11-candidate-0934 employee-net11-successor-v3-0934
cd employee-net11-successor-v3-0934
python3 -B -m unittest -v test_employee_net11_successor_v3.py
```

Result: 224 candidate rows, 14 transforms, 88 pagination rows, 26 original controls, 12 new controls passed. The historical profile and manifests were not edited. The proposed new checks are currently not wired into remote focused proof lanes. Required next: independent review of code and pins, integrate via a separately designed source custody dispatcher, retain original historical native baseline and update only proposed current lane SDK/dependency references, rerun all current native proofs and verify their receipts. Do not pass off previous .NET10 or historical receipts as current .NET11 evidence.

## Separate focused-native review plan

`focused-native-review-plan.json` records observed historical merged #72 receipts (SDK 10.0.403, exact old dependency pins) and current #103 ordinary run 51229690809 (SDK 11.0.100, exact new dependency pins; 2,419 of 2,419 tests, no vulnerable packages). These are distinct evidence classes; no fresh focused candidate results are asserted.

The proposed ten focused phases across four lanes keep the 49-case pagination TRX bijection, metadata reader119/baseline176/candidate442, and address/signature characterizer347/269/native118/candidate614/481. The historical baseline runs use a separately owned SDK10/dependency root. Current-only phases use SDK11/current dependency root. Before any new native phase, verify source successor and required toolchain, exact dependencies, physical MemFree ≥4 GiB and authoritative process census. Repeat final source and process checks after bounded settle. No historical receipts become current native evidence; no grants change. An explicit, independently reviewed security servicing overlay may be required for frozen baseline packages; never disable auditing or warnings. The existing focused CI remains fail-closed and is not edited.

`verify_focused_native_review_plan.py` checks the exact plan pin, mandatory controls and separated lane rosters. Eight positive and mutation tests in `test_focused_native_review_plan.py` passed. These controls inspect source and plan only, never invoke SDK/native processes.
