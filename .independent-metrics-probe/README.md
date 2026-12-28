# Review-only Employee metrics dependency follow-through — 28 Dec 2026

Independent off-rig work requested by the owner while the main Codex task waits for a reset. Exact Employee subject e37f7fae012edb0e6c9fce8cfc0da945c44746a9, original ServiceDefaults f938b4b6cb9976ea94fb190f753f77dc84948b56, Contracts fe17b8cea8ace3eef5434f8b29c9038f5c975613. Candidate changes only the external Defaults checkout to f5a753c920d72ac9dafd46311e07b84b92d91eed (merged #130); no existing file or workflow changed. SDK 11.0.100 Linux x64 from Microsoft, official SHA-512 verified, isolated runtime 11.0.0. Candidate reuses NuGet cache, not independent fresh custody. No actual Employee Program, databases, credentials, production or external telemetry executed.

Both exact dependency graphs restored and built seven Release projects. Selected existing EmployeeApplicationServiceTests passed 11/11 for each graph, .NET 11.0.0; VSTest emitted an artifacts-directory warning. This is targeted ordinary testing, not complete or protected native qualification. The included Probe references the Employee API dependency graph, but runs a fresh in-memory TestServer with synthetic data and no external collector.

| Result | Old pin, twice | Updated Defaults, twice |
|---|---|---|
| HTTP | 200 | 200 |
| Counter | missing | 7 |
| Gauge | missing | 2.75 |
| Histogram count | missing | 1 |
| Histogram sum | missing | 0.375 |
| Response bytes | 0 | 3471 |
| Probe exit | 1 | 0 |
| Existing targeted tests | 11/11 pass | 11/11 pass |

The old Defaults pin pairs OpenTelemetry 1.21.0 with a 1.14.0-beta.1 Prometheus exporter. Updated graph uses the aligned 1.22.0 family and 1.22.0-beta.1 exporter. Source SHA-256 2c73438a367d88e0289778674685b73b1d36bb42ef69059afe5781ad9b53d2c5. Reproduce using the exact two dependency roots, a checksum-verified SDK and public NuGet, with no real service configuration. Set MalievWorkspaceRoot to the correct .dependencies directory. From each disposable checkout:

    dotnet msbuild Legacy.Maliev.EmployeeService.slnx -t:Restore -m:1 -nr:false -p:RestoreDisableParallel=true -p:UseLocalMalievDependencies=true
    dotnet msbuild Legacy.Maliev.EmployeeService.Tests/Legacy.Maliev.EmployeeService.Tests.csproj -t:Build -p:Configuration=Release -m:1 -nr:false -p:UseSharedCompilation=false -p:UseLocalMalievDependencies=true
    dotnet test Legacy.Maliev.EmployeeService.Tests/Legacy.Maliev.EmployeeService.Tests.csproj -c Release --no-build --no-restore --filter 'FullyQualifiedName~EmployeeApplicationServiceTests'
    dotnet msbuild .independent-metrics-probe/Probe.csproj -t:Restore -m:1 -nr:false -p:RestoreDisableParallel=true
    dotnet msbuild .independent-metrics-probe/Probe.csproj -t:Build -p:Configuration=Release -m:1 -nr:false -p:UseSharedCompilation=false -p:BuildProjectReferences=false
    (cd .independent-metrics-probe && dotnet bin/Release/net11.0/Probe.dll)

Proposed reviewed successor: align the ordinary build checkout in .github/workflows/_build-and-test.yml to the fixed Defaults commit; first reconcile package/runtime pins and separately version and authorize the protected native qualification inputs. Leave the historical adopted-policy workflow and source guards unchanged, retain #125/#126 and #98. Do not merge this review-only branch as-is, mark #98 complete, change IAM, run financial work or publish. Full ordinary and fresh native tests, independent review and required owner approval remain. Independent Accounting #173 exact 017d50c33e8b1e589cb8147c85c07a6d513fe4f6: 26 portable reader tests in both normal and optimized Python modes passed (52 total), not fresh native proof.

Sanitized local receipt digests:
- Baseline metrics b24ab28040d826f28f13a81208a902621869a005162c1ad20346ccc54e3d765b, repeat 29a59f134c54229e940386f16cd10886e550d40c8cdd6dd72cb444951eca862c.
- Candidate metrics 82097a4804d57fc60853da22be91bc03ea3be000a9134e9d070177e80b16e354, repeat 3da1d15bb03b4d9e6bbb8fc0fc5f4576cc481084ca05d2621d94f9f5010db6e1.
- Baseline build 0386097da5ae8a0d9a257919a8b3120c90cad0ca2bc514340ebf96b1c6f2b149, candidate c9c848b7e56fc5b7e7c623c5c0133d5a14a9eba008568c7c4b8b522c6f9dc572.
- Baseline ordinary unit log 041a8408fe26868324b924fa3d75b28c447ac254d7b60a1bd348909d0bc5f4e3, candidate 7f35abc59f4915993dc1998a0420ebf589b3d20deed65bf7e895c370a47277e8.

Earlier local environment and harness startup failures were preserved separately; not counted as successful tests.
