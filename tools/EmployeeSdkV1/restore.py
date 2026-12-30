"""Compare real restore data to the existing #125 graph and paths without rewriting an observed file."""
import os
from pathlib import Path
import re

from tools.EmployeeExecutionV1.budget import canonical, digest, require
from tools.EmployeeExecutionV1.material import _within
from tools.EmployeeExecutionV1.worker_evidence import PROJECTS, SERVICES, projects
from tools.EmployeeExecutionV1.worker_restore import ROLES, _check_assets
from tools.EmployeeProtectedReceiptV2 import preflight as p
from .configuration import config_paths

OLD_ROOT = Path('/job/Legacy.Maliev.EmployeeService')
OLD = projects(OLD_ROOT, OLD_ROOT / '.dependencies')
BY_ROLE = {role: k for k, role in ROLES.items()}


def _change(row, name, before, after):
    require(canonical(row[name]) == canonical(before), 'unexpected retained path')
    row[name] = after


def current_projection(project, raw, reference, layout):
    """Construct expectations only from the original isolated bytes. Never project the observed object."""
    require(type(raw) is bytes and digest(raw) == reference['isolatedAssets'], 'prior assets digest')
    row = p.decode(raw)
    require(digest(canonical(row)) == reference['normalized'], 'retained graph identity')
    paths = projects(layout.build, layout.dependency)
    restore = row['project']['restore']
    for name in ('projectPath', 'projectUniqueName'):
        _change(restore, name, str(OLD[project]), str(paths[project]))
    _change(restore, 'packagesPath', '/job/packages', str(layout.packages))
    _change(restore, 'outputPath', str(OLD[project].parent / 'obj') + '/', str(paths[project].parent / 'obj') + '/')
    _change(row, 'packageFolders', {'/job/packages': {}}, {str(layout.packages): {}})
    configs = [str(OLD_ROOT / 'nuget.config'), '/job/home/.nuget/NuGet/NuGet.Config']
    if project not in SERVICES:
        configs.insert(0, str(OLD_ROOT / '.dependencies' / project / 'nuget.config'))
    _change(restore, 'configFilePaths', configs, config_paths('current/', layout, project))
    for framework in row['project']['frameworks'].values():
        graph = 'sdk/11.0.100/PortableRuntimeIdentifierGraph.json'
        _change(framework, 'runtimeIdentifierGraphPath', '/sdk/' + graph, str(layout.dotnet.path.parent / graph))
    previous = {str(v): n for n, v in OLD.items()}
    for group in restore['frameworks'].values():
        edges = {}
        for source, record in group['projectReferences'].items():
            require(record == {'projectPath': source} and source in previous, 'unrecognized old project reference')
            revised = str(paths[previous[source]])
            edges[revised] = {'projectPath': revised}
        group['projectReferences'] = edges
    for name, record in row['libraries'].items():
        if record['type'] == 'project':
            peer = name.partition('/')[0]
            for field in ('path', 'msbuildProject'):
                _change(record, field, os.path.relpath(OLD[peer], OLD[project].parent),
                        os.path.relpath(paths[peer], paths[project].parent))
    return row


def historical_inputs(row, key, project, layout, inputs, projection):
    """Only infer fields actually reviewed for the #112 source. A historical projection is incomplete."""
    paths = projects(layout.build, layout.dependency)
    restore = row['project']['restore']
    framework = row['project']['frameworks']['net10.0']
    require(restore['projectStyle'] == 'PackageReference' and restore['SdkAnalysisLevel'] == '10.0.400'
            and restore['configFilePaths'] == config_paths(key, layout, project)
            and framework['runtimeIdentifierGraphPath'] == str(layout.dotnet.path.parent /
                 'sdk/10.0.403/PortableRuntimeIdentifierGraph.json'), 'historical selector or source')
    peers = {str(paths[BY_ROLE[r]]) for r in inputs['projects']}
    require(restore['frameworks']['net10.0']['projectReferences'] ==
            {n: {'projectPath': n} for n in peers}, 'historical direct project closure')
    transitive = [k.partition('/')[0] for k, v in row['libraries'].items() if v['type'] == 'project']
    require(sorted(transitive) == sorted(BY_ROLE[r] for r in projection['projectClosure'][1:]),
            'historical transitive project closure')
    packages = framework.get('dependencies', {})
    require(set(packages) == set(inputs['direct']), 'historical package declarations')
    for name, entry in packages.items():
        require(entry['target'] == 'Package' and entry['version'] == '[' + inputs['direct'][name] + ', )'
                and (entry.get('suppressParent') == 'All') == (name in inputs['private']),
                'historical package ownership or constraint')


def checked_asset(readers, key, layout, project, raw, prior_assets, selected, downloads):
    role, lane = key.split('/')
    paths = projects(layout.build, layout.dependency)
    historical = role == 'historical'
    if historical:
        lane_data = readers.history['packageReconstruction']['lanes'][lane]
        reference = lane_data['projected'][ROLES[project]]
        historical_inputs(p.decode(raw), key, project, layout, lane_data['inputs'][ROLES[project]], reference)
    else:
        require(role == 'current', 'unknown role')
        reference = readers.graph['protectedLocalGraph'][project]
        original = p.read_file(prior_assets / (project + '.json'), 16 * p.MIB)
        expected = current_projection(project, original, reference, layout)
        require(canonical(p.decode(raw)) == canonical(expected), 'full current restore mapping')
    return _check_assets(raw, project, paths, layout.packages, reference, historical, selected, downloads)


def asset_map(readers, key, layout, prior_assets, window):
    files, selected, downloads = {}, {}, set()
    for project, path in projects(layout.build, layout.dependency).items():
        _within(window)
        raw = p.read_file(path.parent / 'obj/project.assets.json', 16 * p.MIB)
        checked_asset(readers, key, layout, project, raw, prior_assets, selected, downloads)
        files[project] = digest(raw)
    require(set(files) == set(PROJECTS), 'all seven restore records required')
    if key.startswith('current/'):
        require(sum(map(len, selected.values())) == 344 and len(downloads) == 2, 'current selection')
    _within(window)
    return files, selected, downloads


def restore_output(raw, layout):
    """No up-to-date, omitted, duplicated, failed or unrelated project may stand for a fresh restore."""
    require(type(raw) is bytes and 0 < len(raw) <= 4 * p.MIB, 'restore output')
    lines = raw.decode().splitlines()
    require(len(lines) == 8 and lines[0] == '  Determining projects to restore...', 'restore transcript')
    observed = set()
    for line in lines[1:]:
        match = re.fullmatch(r'  Restored (/.+\.csproj) \(in [0-9]+(?:\.[0-9]+)? (?:ms|sec|min)\)\.', line)
        require(match and match[1] not in observed, 'restore line or duplicate project')
        observed.add(match[1])
    require(observed == set(map(str, projects(layout.build, layout.dependency).values())),
            'restore output path closure')
    return digest(raw)
