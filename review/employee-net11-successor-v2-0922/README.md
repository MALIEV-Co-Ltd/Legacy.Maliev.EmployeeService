# EmployeeService .NET 11: proposed v2 source successor

**Review-only. Does not authorize SDK, native execution, runtime qualification, merge, or deployment.** Separate from source repository until an independent reviewer accepts exact code and manifest pins.

Predecessor `c0b3ae0a8eb91cdfa35173934cd26b18f6c22420`, candidate `66354361a85cfb14f617925d7d7cf4d02067fb9a`.

- `metadata-v2.json`: 224 exact candidate Git blob, byte-count, mode, SHA-256 rows; 12 exact predecessor/candidate transformations and archived predecessor files; links pagination manifest by SHA256.
- `pagination-v2.json`: 88 historical selected source rows with candidate bindings and prior manifest hash.
- `reviewed_pins.py`: proposed independent review pins, deliberately not an authority.
- `employee_net11_successor_v2.py`: requires exact full candidate source set, forbids symlinks/hardlinks and unsafe paths, accepts two exact historical CRLF checkout representations only, reconstructs the prior source in an owned temporary directory, executes its original unchanged 26 dependency custody controls.
- `test_employee_net11_successor_v2.py`: 12 positive and adversarial controls, all passed locally.
- `build_packet.py`: deterministic authoring/reproduction with the exact two Git commits; never use regenerated arbitrary pins as an approval.

Run from a parent folder containing a clean detached candidate checkout named `employee-net11-candidate-0922`:

```bash
python3 -B employee-net11-successor-v2-0922/employee_net11_successor_v2.py employee-net11-candidate-0922 employee-net11-successor-v2-0922
cd employee-net11-successor-v2-0922
python3 -B -m unittest -v test_employee_net11_successor_v2.py
```

Result: 224 candidate rows, 12 transforms, 88 pagination rows, 26 original controls, 12 new controls passed. The historical profile and manifests were not edited. The proposed new checks are currently not wired into remote focused proof lanes. Required next: independent review of code and pins, integrate via a separately designed source custody dispatcher, retain original historical native baseline and update only proposed current lane SDK/dependency references, rerun all current native proofs and verify their receipts. Do not pass off previous .NET10 or historical receipts as current .NET11 evidence.
