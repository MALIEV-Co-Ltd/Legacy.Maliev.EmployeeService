"""Directly check the physical reader on isolated data. No SDK, restore or native process is invoked."""
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic_ns
from types import SimpleNamespace
import json
import os
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from tools.EmployeeExecutionV1.budget import SECOND, Window, request
from tools.EmployeeExecutionV1.material_inputs import DEFAULTS
from tools.EmployeeExecutionV1.worker_evidence import EvidenceReaders, ReaderInputs, SERVICES, projects
from tools.EmployeeExecutionV1.worker_restore import fresh_assets
from tools.EmployeeProtectedReceiptV2 import preflight as p


class PhysicalRestore(unittest.TestCase):
    """Use exactly seven retained assets, 157 public archives and 344 selected archive members."""

    @classmethod
    def setUpClass(cls):
        raw = Path('/requests/push-main.json').read_bytes()
        readers = ReaderInputs(Path('/sdk'), Path('/sdk/members.json.gz'))
        cls.readers = EvidenceReaders(Path('/vault/inputs'), readers, request(raw, 'push', 'main'))

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.layout = SimpleNamespace(build=root/'review/employee-net11-candidate-v4',
            dependency=root/'review/candidate-dependencies', packages=Path('/prior/packages'),
            dotnet=SimpleNamespace(path=root/'absent/dotnet'), home=root/'home')
        current = projects(self.layout.build, self.layout.dependency)
        self.files = {}
        for name, path in current.items():
            raw = (Path('/prior/assets')/(name+'.json')).read_bytes()
            self.assertEqual(p.sha(raw), self.readers.graph['protectedLocalGraph'][name]['isolatedAssets'])
            row = p.decode(raw)
            restore = row['project']['restore']
            source = self.layout.build if name in SERVICES else self.layout.dependency/name
            restore.update(projectUniqueName=str(path), projectPath=str(path), outputPath=str(path.parent/'obj')+'/',
                           packagesPath='/prior/packages', configFilePaths=[str(source/'nuget.config'),
                               str(root/'home/.nuget/NuGet/NuGet.Config')])
            row['packageFolders'] = {'/prior/packages':{}}
            for group in restore['frameworks'].values():
                paths = [str(current[Path(key).stem]) for key in group['projectReferences']]
                group['projectReferences'] = {s:{'projectPath':s} for s in paths}
            for framework in row['project']['frameworks'].values():
                framework['runtimeIdentifierGraphPath'] = str(root/'absent/sdk/11.0.100/PortableRuntimeIdentifierGraph.json')
            for library in row['libraries'].values():
                if library['type'] == 'project':
                    target = current[Path(library['msbuildProject']).stem]
                    library['msbuildProject'] = library['path'] = os.path.relpath(target, path.parent)
            dest = path.parent/'obj/project.assets.json'
            dest.parent.mkdir(parents=True)
            dest.write_text(json.dumps(row))
            self.files[name] = dest

    def read(self):
        start = monotonic_ns()
        return fresh_assets(self.readers, 'current/metadata', self.layout,
                            Window(start, start+180*SECOND, start+195*SECOND))

    def test_fresh_layout_preserves_all_seven_asset_records_and_no_process_credit(self):
        value = self.read()
        self.assertEqual(value['assets'], {n:p.sha(path.read_bytes()) for n,path in self.files.items()})
        self.assertEqual((value['packages'],value['referenceDownloads'],value['selectedMembers']), (155,2,344))
        self.assertFalse(value['restoreProcessVerified'] or value['executionGranted'])

    def reject(self, change, name=p.SERVICE+'Tests'):
        dest = self.files[name]
        row = p.decode(dest.read_bytes())
        change(row)
        dest.write_text(json.dumps(row))
        with self.assertRaises(p.Invalid):
            self.read()

    def test_wrong_home_configuration(self):
        def change(row):
            row['project']['restore']['configFilePaths'][-1] = '/job/home/.nuget/NuGet/NuGet.Config'
        self.reject(change)

    def test_inherited_service_configuration_in_sibling_peer(self):
        def change(row):
            row['project']['restore']['configFilePaths'].insert(1, str(self.layout.build/'nuget.config'))
        self.reject(change, DEFAULTS)

    def test_missing_direct_project_reference(self):
        def change(row):
            row['project']['restore']['frameworks']['net11.0']['projectReferences'].popitem()
        self.reject(change)

    def test_other_sdk_runtime_graph(self):
        def change(row):
            framework = row['project']['frameworks']['net11.0']
            framework['runtimeIdentifierGraphPath'] = framework['runtimeIdentifierGraphPath'].replace('11.0.100','11.0.101')
        self.reject(change)

    def test_unrelated_direct_constraint(self):
        self.reject(lambda row: row['projectFileDependencyGroups']['net11.0'].append('Foreign >= 1.0.0'))

    def test_unreviewed_declared_member(self):
        self.reject(lambda row: row['libraries']['xunit/2.9.3']['files'].append('lib/extra.dll'))

    def test_existing_target_check_still_refuses_drift(self):
        self.reject(lambda row: row['targets']['net11.0']['xunit/2.9.3']['dependencies'].popitem())


if __name__ == '__main__':
    unittest.main(verbosity=2)
