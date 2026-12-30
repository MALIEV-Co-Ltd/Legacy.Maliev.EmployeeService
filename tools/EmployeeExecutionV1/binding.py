"""Bind literal argv to externally authenticated immutable tools and independently owned private roots."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat

from .budget import Piece, digest, native_cap, require
from .child import Command, Executable, stable


@dataclass(frozen=True)
class Layout:
    build: Path
    dependency: Path
    predecessor: Path
    controls: Path
    parser: Path
    evidence: Path
    compiler: Path
    home: Path
    temp: Path
    scratch: Path
    packages: Path
    selector: Path
    parser_owner: Path
    baseline_address: Path
    baseline_signature: Path
    python: Executable
    timeout: Executable
    dotnet: Executable
    search: tuple[Path, ...]


def read_exact(path, limit=4194304):
    require(path.is_absolute() and path.resolve(strict=True) == path, 'file path binding')
    before = path.stat(follow_symlinks=False)
    require(stat.S_ISREG(before.st_mode) and before.st_nlink == 1
            and 0 < before.st_size <= limit, 'one bounded regular file')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as stream:
        require(stable(os.fstat(stream.fileno())) == stable(before), 'file replacement')
        raw = stream.read(limit + 1)
        require(len(raw) == before.st_size and stable(before) == stable(os.fstat(stream.fileno()))
                and stable(before) == stable(path.stat(follow_symlinks=False)), 'file drift')
    return raw


def _verified(path, sha):
    require(digest(read_exact(path)) == sha, 'source file binding')


def one_trx(directory, expected):
    require(directory.resolve(strict=True) == directory and directory.is_dir(), 'native directory')
    files = list(directory.iterdir())
    require(len(files) == 1, 'native output count')
    path, = files
    require(path.suffix == '.trx' and (expected is None or path.name == expected)
            and '\\' not in path.name and len(path.name.encode()) <= 255
            and not any(ord(c) < 32 for c in path.name), 'native filename')
    result = read_exact(path)
    require(list(directory.iterdir()) == files, 'native output drift')
    return path.name, result


def _ordered(folders):
    for i, root in enumerate(folders):
        require(root.is_absolute() and root.resolve(strict=True) == root and root.is_dir()
                and not any(c in str(root) for c in '{}\r\n:;'), 'canonical directory')
        for other in folders[:i]:
            require(not root.is_relative_to(other) and not other.is_relative_to(root), 'directory separation')


def _layout(layout, key, event):
    role, lane = key.split('/')
    review = layout.predecessor.parent
    require(review.name == 'review' and layout.predecessor.name == 'employee-net10-predecessor'
            and layout.controls == review / 'employee-net11-successor-v3-0934'
            and layout.parser == review / 'parser-source'
            and layout.scratch == layout.temp / 'private-tmp', 'review and temporary paths')
    for name, root in (('address', layout.baseline_address), ('signature', layout.baseline_signature)):
        expected = f"employee-{name}-input-native-{event['run']}-{event['attempt']}"
        require(root == layout.temp / expected, 'exact historical baseline root')
    if role == 'historical':
        candidate = {'metadata': layout.predecessor / '.metadata-baseline',
                     'address': layout.baseline_address, 'signature': layout.baseline_signature}[lane]
        selector = review if lane == 'metadata' else layout.temp
    else:
        candidate = review / 'employee-net11-candidate-v4'
        selector = review
    require(layout.build == candidate and layout.selector == selector, 'build or selector location')
    require(layout.dependency == review / ('historical-dependencies' if role == 'historical'
                                           else 'candidate-dependencies'), 'peer root')


def _metadata_configuration(layout):
    # #112 uses a prepared baseline directly below the unmodified predecessor.
    require(layout.build == layout.predecessor / '.metadata-baseline'
            and layout.selector == layout.predecessor.parent, 'historical metadata selector')
    nuget = 'aec93b5637ab6d62470979a008990a4a336a287ab83a3f2541849ae735674055'
    expected = {
        layout.predecessor / 'Directory.Build.props':
            'e67e4d1fcc79cd080b065e8abb8b7b88898462e22389a1c1de7232b305f2bf79',
        layout.build / 'Directory.Build.props':
            'b03b93e505f9bd0f5d396c5041d9b35d6cfccb454384ba8151e55e05edf45083',
        layout.predecessor / 'nuget.config': nuget,
        layout.build / 'nuget.config': nuget,
    }
    for path, sha in expected.items():
        require(path.is_file(), 'missing historical metadata configuration')
        _verified(path, sha)
    return expected.keys()


def _configuration(layout, profile, key):
    # The broker also authenticates the complete profile and config closure, including machine policies,
    # per-source NuGet.Config, nested imports, loaded files, plugins, workload and Python installation.
    _ordered([layout.build, layout.dependency, layout.home, layout.scratch, layout.packages,
              layout.evidence, layout.compiler, layout.parser_owner, layout.parser])
    require(layout.selector in layout.build.parents, 'external SDK selector required')
    _verified(layout.selector / 'global.json', profile['selectorSha256'])
    metadata = key == 'historical/metadata'
    reviewed = _metadata_configuration(layout) if metadata else ()
    for folder in (layout.build, *layout.build.parents, *layout.dependency.parents):
        for file in folder.iterdir():
            name = file.name.lower()
            if name == 'global.json':
                require(folder == layout.selector and file.name == name, 'unreviewed selector')
            if (folder != layout.build or metadata) and file not in reviewed:
                require(name not in {'nuget.config', 'directory.build.props', 'directory.build.targets',
                                     'directory.packages.props', 'directory.build.rsp', 'msbuild.rsp'},
                        'unreviewed configuration ancestor')


def _tokens(argv, fields):
    values = tuple(re.sub(r'\{([^{}]+)\}', lambda m: str(fields[m[1]]), token) for token in argv)
    require(all(t and not any(c in t for c in ('{', '}', '\x00', '\n', '\r')) for t in values),
            'unresolved argument')
    return values


def descriptor(job, ref, piece: Piece):
    """The frozen request is untouched. Only native seconds may decrease in this separate profile."""
    label = piece.label
    phases = {row['identity']: row for row in job['phases']}
    if piece.kind == 'control':
        key, index = label[len('control/'):].rsplit('/', 1)
        call = ref['calls'][key]
        require(call['step'] == piece.step, 'control placement')
        return call['invocations'][int(index)]['argv'], call['source'], call
    if piece.kind == 'parser':
        parser = phases[label[len('parse/'):]]['parser']
        return parser['argv'], parser['sourceCommit'], parser
    if piece.kind == 'native':
        source = phases[label]['requested']
        argv = list(source['argv'])
        require(argv[:6] == source['timeoutPrefix'] and piece.seconds == native_cap(label), 'phase prefix')
        argv[3] = f'{piece.seconds}s'
    else:
        require(piece.kind == 'sdk', 'no indirect operation')
        source, = [a for a in job['build']['actions'] if a['operation'] == label]
        argv = source['argv']
        require(argv[3] == f'{piece.seconds}s', 'SDK ceiling')
    return argv, job['build']['sourceCommit'], source


def bind(r, key, piece, layout, event, *, actual_exit=None, view=None):
    plan = r['selectedPlan']
    role = key.split('/')[0]
    profile = r['dependencies']['profiles'][role]
    _layout(layout, key, event)
    fields = dict(buildRoot=layout.build, dependencyRoot=layout.dependency, evidenceRoot=layout.evidence,
                  disposablePredecessorRoot=layout.predecessor, historicalControlsDirectory=layout.controls,
                  parserRoot=view.cwd if view else layout.parser, observedAbsoluteSysExecutable=layout.python.path)
    env = dict(HOME=str(layout.home), TMPDIR=str(layout.scratch), RUNNER_TEMP=str(layout.temp),
               PYTHONDONTWRITEBYTECODE='1', PYTHONNOUSERSITE='1', LANG='C.UTF-8', LC_ALL='C.UTF-8', TZ='UTC',
               GITHUB_REPOSITORY=r['repository'], GITHUB_RUN_ID=str(event['run']),
               GITHUB_RUN_ATTEMPT=str(event['attempt']), GITHUB_SHA=event['githubSha'])
    argv, source, row = descriptor(plan['jobs'][key], plan['reference'], piece)
    cwd = fields[row['cwd'][1:-1]]
    py = piece.kind in ('control', 'parser')
    if piece.kind == 'control':
        for name, sha in row['modules'].items():
            _verified(cwd / (Path(name).name if role == 'historical' else name), sha)
        if role == 'historical':
            env.update(EMPLOYEE_HISTORICAL_TEST_SOURCE=str(layout.predecessor),
                       EMPLOYEE_HISTORICAL_TEST_METADATA=str(layout.predecessor / '.metadata-baseline'),
                       EMPLOYEE_HISTORICAL_TEST_ADDRESS=str(layout.baseline_address),
                       EMPLOYEE_HISTORICAL_TEST_SIGNATURE=str(layout.baseline_signature))
            if piece.label.endswith('/90/0'):
                env['EMPLOYEE_HISTORICAL_TEST_DEPS'] = str(layout.dependency)
    elif piece.kind == 'parser':
        require(type(actual_exit) is int and actual_exit in (0, 1), 'actual native exit')
        fields['actualNativeExit'] = actual_exit
        require(('focused' in row) == (view is not None), 'focused handoff required')
        _verified(cwd / row['path'], row['sha256'])
        _verified(cwd / row['roster'], row['rosterSha256'])
    else:
        _configuration(layout, profile, key)
        require(layout.dependency.name == profile['dependencyBinding']['MalievWorkspaceRoot'],
                'exact dependency profile')
        env.update({name: _tokens((value,), fields)[0] for name, value in profile['nativeEnvironment'].items()})
        env.update(DOTNET_ROOT=str(layout.dotnet.path.parent), DOTNET_CLI_HOME=str(layout.home),
                   NUGET_PACKAGES=str(layout.packages), UseLocalMalievDependencies='true')
        if piece.label == 'build':
            env['VSTestResultsDirectory'] = str(layout.compiler)
    command = _tokens(argv, fields)
    if view:
        require(command == view.argv and cwd == view.cwd, 'exact handoff invocation')
    return Command(piece.label, command, cwd, layout.python if py else layout.timeout,
                   layout.search, tuple(sorted(env.items())), source, None if py else layout.dotnet,
                   1048576 if py else 4194304)
