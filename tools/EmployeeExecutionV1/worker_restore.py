"""Real seven-project assets and package checks, keeping earlier evidence separate from a fresh restore."""
import base64
import hashlib
import io
import os
from pathlib import Path, PurePosixPath
import zipfile

from tools.EmployeeProtectedReceiptV2 import preflight as p
from .material import _within
from .material_files import digest, read_regular, relative
from .material_inputs import DEFAULTS, CONTRACTS
from .worker_evidence import PUBLIC, SERVICES, PROJECTS, projects, evidence

FAMILIES = ('compile', 'runtime', 'resource', 'contentFiles', 'build', 'runtimeTargets', 'buildMultiTargeting')
ROLES = {DEFAULTS:'Defaults', CONTRACTS:'Contracts'} | {n:n.removeprefix(p.SERVICE) for n in SERVICES}


def _metadata(root):
    owner = p.directory(root)
    try:
        value, _ = read_regular(owner, '.nupkg.metadata')
    finally:
        os.close(owner)
    return p.decode(value)


def _package(packages, identity, selected, expected, physical):
    path = packages / relative(identity.lower())
    filename = identity.lower().replace('/', '.') + '.nupkg'
    raw = p.read_file(path / filename, 64*p.MIB)
    meta = _metadata(path)
    sidecar = p.read_file(path / (filename + '.sha512'), 512)
    arch = hashlib.sha512(raw).digest()
    p.require(meta['source'] == PUBLIC and meta['contentHash'] == expected['content'] and
              len(raw) == expected['bytes'] and p.sha(raw) == expected['sha256'] and
              arch.hex() == expected['sha512'] and base64.b64decode(sidecar.strip(), validate=True) == arch,
              'NuGet package origin, archive identity or metadata')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = z.namelist()
        p.require(len(names) == len(set(names)) and set(selected) <= set(names) and
                  '.signature.p7s' in names and z.getinfo('.signature.p7s').file_size > 0,
                  'signed archive or target member missing')
        # Digest and signature presence preserve the prior archive. Independent issuer validation is still required.
        if physical:
            for name in selected:
                file = path / relative(name)
                observed = p.read_file(file, 128*p.MIB)
                p.require(z.read(name) == observed, 'selected physical NuGet asset differs')
    return dict(bytes=len(raw), archiveSha256=p.sha(raw), selected=len(selected), signaturePresent=True)


def _targets(row, project, reference, historical, selected, downloads):
    names = ['net10.0'] if historical else (['net10.0', 'net11.0'] if project not in SERVICES else ['net11.0'])
    restore = row['project']['restore']
    p.require(list(row['targets']) == names == restore['originalTargetFrameworks'] ==
              list(row['project']['frameworks']) == list(restore['frameworks']), 'target framework closure')
    combined = set()
    for tfm, target in row['targets'].items():
        by_id = {name.partition('/')[0].lower():name for name in target}
        p.require(len(by_id) == len(target), 'ambiguous resolved target')
        combined.update(target)
        observed = {}
        for name, data in target.items():
            library = row['libraries'][name]
            p.require(data['type'] == library['type'], 'project or package mismatch')
            edges = {}
            for dep, version in data.get('dependencies', {}).items():
                p.require(dep.lower() in by_id, 'unresolved dependency edge')
                edges[dep] = [version, by_id[dep.lower()]]
            if data['type'] == 'project':
                p.require(data['framework'] == '.NETCoreApp,Version=v' + tfm[3:], 'peer target drift')
                continue
            observed[name] = edges
            kinds = data.keys() - {'type','dependencies','frameworkReferences'}
            p.require(kinds <= set(FAMILIES), 'unknown asset role')
            for kind in kinds:
                for asset in data[kind]:
                    if PurePosixPath(relative(asset)).name != '_._':
                        p.require(asset in library['files'], 'asset not declared in project library')
                        selected.setdefault(name, set()).add(asset)
        config = row['project']['frameworks'][tfm]
        p.require(all(name.lower() in by_id for name in config.get('dependencies', {})),
                  'missing direct dependency')
        refs = set()
        for dep in config.get('downloadDependencies', []):
            p.require(dep['version'] == '[10.0.15, 10.0.15]' and not historical, 'unreviewed reference pack')
            refs.add(dep['name'].lower() + '/10.0.15')
        downloads.update(refs)
        if historical:
            p.require(set(observed) == set(reference['packageIds']), 'historical projection identity drift')
            p.same(observed, reference['edges'], 'historical package graph differs from proposal')
        else:
            expected = reference['targets'][tfm]
            p.require(expected['targetSha256'] == digest(target) and sorted(target) == expected['identities']
                      and sorted(refs) == expected['downloads'], 'target or reference pack drift')
    p.require(combined == set(row['libraries']), 'unaccounted project library')


def _check_assets(raw, project, paths, package_root, reference, historical, selected, downloads):
    row = p.decode(raw)
    restore = row['project']['restore']
    file = paths[project]
    p.require(not row.get('logs') and restore['projectName'] == project and
              restore['projectPath'] == restore['projectUniqueName'] == str(file) and
              restore['outputPath'] == str(file.parent / 'obj') + '/' and restore['packagesPath'] == str(package_root)
              and row['packageFolders'] == {str(package_root):{}} and restore['sources'] == {PUBLIC:{}}
              and restore['warningProperties']['allWarningsAsErrors'] is True and
              restore['restoreAuditProperties'] == dict(enableAudit='true', auditMode='all', auditLevel='low'),
              'wrong restore source, scope, output or audit settings')
    if not historical:
        p.require(restore['SdkAnalysisLevel'] == '11.0.100', 'current restore analysis level')
    allowed = {str(path) for path in paths.values()} - {str(file)}
    for values in restore['frameworks'].values():
        for path, edge in values['projectReferences'].items():
            p.require(path in allowed and edge['projectPath'] == path, 'project reference root')
    packages = {}
    for name, item in row['libraries'].items():
        p.require(item['type'] in ('package', 'project'), 'unknown library type')
        if item['type'] == 'package':
            p.require(item['path'] == name.lower() and '/' in name and name.count('/') == 1, 'package layout')
            packages[name] = item['sha512']
        else:
            peer = name.partition('/')[0]
            p.require(peer in paths and peer != project and item['path'] == item['msbuildProject'] ==
                      os.path.relpath(paths[peer], file.parent), 'resolved project path')
    _targets(row, project, reference, historical, selected, downloads)
    return packages


def _references(readers, historical):
    if historical:
        reference = readers.history['packageReconstruction']
        p.require(reference['officialResolvedGraph'] is False and
                  reference['evidenceOfHistoricalPackageInstallation'] is False, 'prior graph is a projection')
        return {k:dict(content=v['nugetContentSha512'], bytes=v['bytes'], sha256=v['archiveSha256'],
                       sha512=v['archiveSha512']) for k,v in reference['packages'].items()}
    return {k:dict(content=v['nugetHash'], bytes=v['size'], sha256=v['sha256'],
                   sha512=base64.b64decode(v['zipSha512'], validate=True).hex())
            for k,v in readers.graph['packageEvidence']['entries'].items() if v['role'] == 'resolved'}


def _current_mapping(raw, project, reference, layout):
    """Bind a fresh protected restore to its own roots and all fields of the #125 isolated graph."""
    # Compare a separate decoded object. Keep the original physical bytes, checks and receipt unchanged.
    row = p.decode(raw)
    restore = row['project']['restore']
    retained = Path('/job/Legacy.Maliev.EmployeeService')
    earlier = projects(retained, retained / '.dependencies')
    actual = projects(layout.build, layout.dependency)
    current, prior = actual[project], earlier[project]

    def compare(record, field, fresh, previous):
        p.same(record[field], fresh, 'unexpected fresh restore path')
        record[field] = previous

    for field in ('projectPath', 'projectUniqueName'):
        compare(restore, field, str(current), str(prior))
    compare(restore, 'outputPath', str(current.parent / 'obj') + '/', str(prior.parent / 'obj') + '/')
    compare(restore, 'packagesPath', str(layout.packages), '/job/packages')
    compare(row, 'packageFolders', {str(layout.packages):{}}, {'/job/packages':{}})

    # The retained peers lived below the service. Each fresh peer is in a sibling repository and
    # therefore inherits its own NuGet source and the isolated job profile only.
    previous = [str(retained / 'nuget.config'), '/job/home/.nuget/NuGet/NuGet.Config']
    root = layout.build
    if project not in SERVICES:
        root = layout.dependency / project
        previous.insert(0, str(retained / '.dependencies' / project / 'nuget.config'))
    configs = [str(root / 'nuget.config'), str(layout.home / '.nuget/NuGet/NuGet.Config')]
    compare(restore, 'configFilePaths', configs, previous)
    graph = 'sdk/11.0.100/PortableRuntimeIdentifierGraph.json'
    for data in row['project']['frameworks'].values():
        compare(data, 'runtimeIdentifierGraphPath', str(layout.dotnet.path.parent / graph), '/sdk/' + graph)

    lookup = {str(path):name for name,path in actual.items()}
    for target in restore['frameworks'].values():
        refs = {}
        for path, value in target['projectReferences'].items():
            p.require(path in lookup and value == {'projectPath':path}, 'fresh project reference')
            old = str(earlier[lookup[path]])
            refs[old] = {'projectPath':old}
        target['projectReferences'] = refs
    for name, entry in row['libraries'].items():
        if entry['type'] == 'project':
            peer = name.partition('/')[0]
            p.require(peer in actual, 'unknown fresh project')
            for field in ('path', 'msbuildProject'):
                compare(entry, field, os.path.relpath(actual[peer], current.parent),
                        os.path.relpath(earlier[peer], prior.parent))
    p.require(digest(row) == reference['normalized'], 'protected restore differs from retained graph')


def _check(readers, key, assets, roots, package_source, window, *, physical, layout=None):
    _within(window)
    role, lane = key.split('/')
    historical = role == 'historical'
    p.require(set(assets) == set(PROJECTS) and role in ('historical','current') and
              (not historical or lane in ('metadata','address','signature')), 'seven real asset files required')
    expected = _references(readers, historical)
    selected, contents, refs = {}, {}, set()
    for name in PROJECTS:
        if historical:
            reference = readers.history['packageReconstruction']['lanes'][lane]['projected'][ROLES[name]]
        else:
            reference = readers.graph['protectedLocalGraph'][name]
            if physical:
                p.require(layout is not None, 'fresh layout required')
                _current_mapping(assets[name], name, reference, layout)
            else:
                p.require(p.sha(assets[name]) == reference['isolatedAssets'] and
                          digest(p.decode(assets[name])) == reference['normalized'], 'prior isolated assets')
        items = _check_assets(assets[name], name, *roots, reference, historical, selected, refs)
        for k, value in items.items():
            p.require(k in expected and value == expected[k]['content'] and contents.setdefault(k, value) == value,
                      'inconsistent package identity or content hash')
    p.require(contents.keys() == expected.keys(), 'resolved package set')
    packages = {}
    for identity in sorted(contents.keys() | refs):
        _within(window)
        if identity in refs:
            v = readers.graph['packageEvidence']['entries'][identity]
            p.require(v['role'] == 'reference-download', 'reference pack source')
            meta = dict(content=v['nugetHash'], bytes=v['size'], sha256=v['sha256'],
                        sha512=base64.b64decode(v['zipSha512'], validate=True).hex())
        else:
            meta = expected[identity]
        packages[identity] = _package(package_source, identity, selected.get(identity, ()), meta, physical)
    _within(window)
    return evidence('fresh-restore-material' if physical else 'previous-local-graph', projects=len(assets),
                    assets={k:p.sha(v) for k,v in assets.items()}, packages=len(contents),
                    referenceDownloads=len(refs), signedArchives=len(packages), packageSetSha256=digest(packages),
                    selectedMembers=sum(v['selected'] for v in packages.values()), physicalSelectionChecked=physical,
                    independentSignatureTrustVerified=False, restoreProcessVerified=False,
                    historicalReferenceWasProjection=historical)


def prior_assets(readers, assets, packages, window):
    # These absolute paths identify the already retained local build, never a newly accepted restore.
    root = Path('/job/Legacy.Maliev.EmployeeService')
    return _check(readers, 'current/local', assets, (projects(root, root / '.dependencies'), Path('/job/packages')),
                  packages, window, physical=False)


def fresh_assets(readers, key, layout, window):
    paths = projects(layout.build, layout.dependency)
    files = {k:p.read_file(path.parent / 'obj/project.assets.json', 16*p.MIB) for k,path in paths.items()}
    return _check(readers, key, files, (paths, layout.packages), layout.packages, window, physical=True, layout=layout)
