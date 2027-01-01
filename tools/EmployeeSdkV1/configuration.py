"""Compare the precise source settings and loader inputs. Do not read machine or user configuration."""
import os
import re

from tools.EmployeeExecutionV1.binding import _configuration
from tools.EmployeeExecutionV1.budget import digest, require
from tools.EmployeeExecutionV1.material_files import root_id
from tools.EmployeeExecutionV1.material_inputs import CONTRACTS, DEFAULTS
from tools.EmployeeExecutionV1.worker_evidence import PUBLIC, SERVICES, projects
from tools.EmployeeProtectedReceiptV2 import preflight as p

NUGET = 'aec93b5637ab6d62470979a008990a4a336a287ab83a3f2541849ae735674055'
PROPS = {
    'current': '6c297effd2befe5612e4bc6330bf9c97469dcc9892c5dc8dba5770e70d07dd4e',
    'predecessor': 'e67e4d1fcc79cd080b065e8abb8b7b88898462e22389a1c1de7232b305f2bf79',
    'historical': 'b03b93e505f9bd0f5d396c5041d9b35d6cfccb454384ba8151e55e05edf45083',
    ('historical', DEFAULTS): '56228ebe62fe27ad7377a27dcbd954968cd05aaf8ae5a3fa113f3e1da773a8de',
    ('historical', CONTRACTS): '1ed87f1b0cf8d42c77558b99547a1eb0c444f222527b6932e5586cbd3e42c2bc',
    ('current', DEFAULTS): '10c46c85cc0761eb24f514e184b5b25e13aaf233f98d20653d4dfbc60e832b92',
    ('current', CONTRACTS): '20cd5b83c1e7dc5422a9d812c4d9d1d5b796d1351d3ce13d474e108c718198cd',
}
PEER_GLOBAL = {
    'historical': 'b48d6da8fa62c0da7cc8a2da4ea036ac55836660a448ba533135abb5b8451b73',
    'current': 'cb03931434c87ddfd2e74d473b0c23215557cfbd4fd5ccb294e69a6f54f7592e',
}
CANDIDATES = frozenset(('global.json', 'nuget.config', 'directory.build.props', 'directory.build.targets',
                        'directory.build.rsp', 'directory.packages.props', 'msbuild.rsp', 'nuget.targets',
                        'directory.solution.props', 'directory.solution.targets', 'directory.solution.rsp',
                        'packages.lock.json', 'nuget.defaults.config'))


def user_config(layout):
    # This is the disposable allocated HOME only. There is no discovery of any ambient user or credential.
    return layout.home / '.nuget/NuGet/NuGet.Config'


def config_paths(key, layout, project):
    if project in SERVICES:
        roots = [layout.build]
        if key == 'historical/metadata':
            roots.append(layout.predecessor)
    else:
        require(project in (DEFAULTS, CONTRACTS), 'unknown peer configuration')
        roots = [layout.dependency / project]
    return [str(root / 'nuget.config') for root in roots] + [str(user_config(layout))]


def _user_source(raw):
    """Restrict the fresh CLI profile to the default public v3 feed. No ambient INI/XML parser."""
    source = re.escape(PUBLIC.encode())
    require(type(raw) is bytes and 0 < len(raw) <= 1024 and re.fullmatch(
        rb'(?:\xef\xbb\xbf)?<\?xml version="1\.0" encoding="utf-8"\?>\s*'
        rb'<configuration>\s*<packageSources>\s*'
        rb'<add key="nuget\.org" value="' + source + rb'" protocolVersion="3"\s*/>\s*'
        rb'</packageSources>\s*</configuration>\s*', raw), 'unreviewed CLI source configuration')
    return digest(raw)


def configuration(key, layout, profile, *, require_user):
    _configuration(layout, profile, key)
    role = key.split('/')[0]
    selected = layout.selector / 'global.json'
    expected = {selected: profile['selectorSha256']}
    project_roots = {layout.build: role}
    if key == 'historical/metadata':
        project_roots[layout.predecessor] = 'predecessor'
    for peer in (DEFAULTS, CONTRACTS):
        root = layout.dependency / peer
        project_roots[root] = (role, peer)
        expected[root / 'global.json'] = PEER_GLOBAL[role]
    for root, label in project_roots.items():
        expected[root / 'Directory.Build.props'] = PROPS[label]
        expected[root / 'nuget.config'] = NUGET
    paths = projects(layout.build, layout.dependency)
    found = set()
    for folder in {f for path in paths.values() for f in path.parents}:
        root_id(folder)
        for path in folder.iterdir():
            if path.name.lower() in CANDIDATES or path.name.lower().endswith(('.rsp', '.slnx.targets')):
                found.add(path)
    require(found == set(expected), 'unknown, mis-cased, misplaced or missing configuration')
    for path, sha in expected.items():
        require(digest(p.read_file(path, 1048576)) == sha, 'configuration input drift')
    require(p.decode(p.read_file(selected, 512)) == profile['globalJson']
            and profile['globalJson'] == dict(sdk=dict(version=profile['toolchain']['sdk'],
                                                      rollForward='disable', allowPrerelease=False)),
            'selector policy')
    root_id(layout.home, private=True)
    special = user_config(layout)
    # Only on the separately held job profile. Reject additional feeds, plugins and policy files.
    for path in layout.home.rglob('*'):
        name = path.name.lower()
        require(not path.is_symlink() and name not in ('plugins', 'credentialproviders', 'nuget.defaults.config')
                and (not name.endswith(('.config', '.rsp')) or path == special),
                'foreign user configuration or plugin')
    if require_user or os.path.lexists(special):
        expected[special] = _user_source(p.read_file(special, 1024))
    return {str(path): sha for path, sha in expected.items()}


def fresh_outputs(layout):
    """After the version observation, immediately before restore, every project must be new."""
    for target in (layout.packages, layout.compiler):
        root_id(target, private=True)
        require(not any(target.iterdir()), 'prior packages or compiler output')
    for path in projects(layout.build, layout.dependency).values():
        root_id(path.parent)
        require(not any(x.name.lower() in ('obj', 'bin') for x in path.parent.iterdir()),
                'residual project output before restore')
    for path in (layout.home / '.nuget/packages', layout.home / '.local/share/NuGet/v3-cache',
                 layout.home / '.local/share/NuGet/http-cache'):
        require(not os.path.lexists(path) or (root_id(path) and not any(path.iterdir())), 'prior restore cache')
