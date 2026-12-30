"""Check archives against their #125 packet records. Preserve every expanded package path separately."""
import base64
from pathlib import PurePosixPath

from tools.EmployeeExecutionV1.budget import canonical, digest, require
from tools.EmployeeExecutionV1.material import _within
from tools.EmployeeExecutionV1.material_files import inspect, relative
from tools.EmployeeExecutionV1.worker_restore import _references
from .signing import archive_fact, PrimaryIntegrity


def references(readers, historical):
    expected = _references(readers,historical)
    if not historical:
        for name,value in readers.graph['packageEvidence']['entries'].items():
            if value['role'] == 'reference-download':
                expected[name] = dict(content=value['nugetHash'],bytes=value['size'],sha256=value['sha256'],
                                      sha512=base64.b64decode(value['zipSha512'],validate=True).hex())
    require(len(expected) == (140 if historical else 157), 'protected package count')
    return expected


def materialized(key, files):
    project = key.split('/')[0].lower()
    result = {}
    for name,sha in files.items():
        if name in ('[Content_Types].xml','_rels/.rels') or name.startswith('package/services/metadata/core-properties/'):
            continue
        if name.lower() == project+'.nuspec':
            name = name.lower()
        require(name not in result, 'ambiguous archive path')
        result[name] = sha
    require(project+'.nuspec' in result and '.signature.p7s' in result and len(files)-len(result)==3,
            'NuGet expanded inventory')
    return result


def signed_archives(readers, role, packages, window):
    require(role in ('current','historical'), 'SDK package track')
    expected = references(readers,role=='historical')
    verifier = PrimaryIntegrity()
    facts, files = {}, {}
    for key, fields in sorted(expected.items()):
        _within(window)
        fact, members = archive_fact(packages,key,fields,verifier)
        if role == 'historical':
            row = readers.history['packageReconstruction']['packages'][key]
            require(fact.member_inventory_sha256 == row['memberDigest'] and len(members)==row['memberCount'],
                    'historical package members')
        facts[key] = fact
        files[key] = materialized(key,members)
    _within(window)
    return facts,files


def expanded(packages, facts, members, window):
    """The actual job must have a complete isolated cache, including both downloaded reference packs."""
    expected = {}
    for key,files in members.items():
        prefix = key.lower()+'/'
        expected.update({prefix+relative(n):sha for n,sha in files.items()})
        archive = prefix+key.lower().replace('/','.')+'.nupkg'
        expected[archive] = facts[key].archive_sha256
        # Metadata and sidecars were independently checked against the content and raw wire digests.
        expected[archive+'.sha512'] = None
        expected[prefix+'.nupkg.metadata'] = None
    _within(window)
    # Use the original reader's bounded input inventory for source files and its streaming generated mode
    # for arbitrary sized package binaries. Every observed directory and file must match the fixed archive.
    ids = {n.split('/')[0] for n in expected}
    _,_,observed = inspect(packages,set(),generated=ids)
    wanted = {str(part) for path in expected for part in PurePosixPath(path).parents if part.parts}
    require(set(observed) == set(expected) | wanted, 'unexpected or missing package material')
    for path,record in observed.items():
        if path in wanted:
            require(record[0] == 'directory', 'package directory')
        else:
            require(record[0] == 'file' and (expected[path] is None or expected[path] == record[3]),
                    'physical package bytes')
    _within(window)
    return digest(canonical(observed))
