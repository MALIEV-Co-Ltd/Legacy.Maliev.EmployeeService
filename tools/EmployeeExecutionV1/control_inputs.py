"""Compare retained Python module loads and helper projections for the original Employee controls."""
import ast
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from .binding import read_exact
from .budget import canonical, digest, require
from .child import _resolve
from .material_inputs import DEFAULTS, CONTRACTS
from .process_custody import _hash, _plain
PINS = MappingProxyType({
    'employee_artifact_transport_profile': 'f9b6397773af87a557fb2162f74b7799c983e3b6121dc3946605ff9aab37c152',
    'employee_dependency_profile': '6113db137bb6bb5d1b74f0ddbae64d6b53b7fd8b5c07b8ce80569ba62532beb0',
    'employee_net11_successor_v3': '1b196e66bc8e204af039395db4587bc553c502c76f555a4522472613e7d37981',
    'qualify_historical_bcl_serviced_baseline': 'b98570d7a8fd4be03aa25c9c0dbd0993e62b06b6565de9b0ca29b786da1b28e4',
    'qualify_historical_serviced_baseline': 'e24e657fd769f590a01c7fd6ecdd8d6cf76ec28c681ea77f5d6c29ea20d1d407',
    'qualify_pagination_candidate': 'b5d6b0639663618dcd166c5ccfd2ff138b8311fca4ec9b5e6d955fb2dcb89ce2',
    'reviewed_pins': 'f8251704a46e814293a281819aaaae0a487ce76f73d689a66cace0e9777eb62c',
    'test_employee_address_input_proof': 'db653d716ad207aeaea2327e0a5231787cbe2e102e879f7d12b7b9e49a87bf31',
    'test_employee_dependency_profile': '6e56c5f69dba1eb34bb2327769d2cd58eb04dc11e6aa74a794fdafe360b7d4b7',
    'test_employee_metadata_proof': '00e0425ed56d99a28a0ad8db3871d44450dcc10b2161b0e481d42203f552db5b',
    'test_employee_pagination_focused_validator': '27f244d5ea9d0980fcb0b1e8cff9af5ef125e033c6e49e755157757fd5ce84f4',
    'test_employee_signature_input_proof': '10f6da521f9414bb4583ec55fe15ae5c0075b3d36fd68e0b1a393200f75f8eff',
    'test_historical_bcl_servicing': 'e5475295909b5a322615c41e6f7769e278411a8ad0f1a8e7eccd70c05a204523',
    'test_historical_servicing_overlay': '7547ffa7887f741c2c76e7b47e67ddeb2df5bb9a0dce679136495372afadf82a',
    'verify_employee_address_input_proof': '617882a3825ec108f55d920383c247fd41870844a35eb74b74b250fb27a9cacf',
    'verify_employee_metadata_proof': '8b5153693f71495ee61db8f4791e899f74e52166f5251d8c0178db46c5cb2194',
    'verify_employee_pagination_focused': '64efa0311fe97911a2fc4ecbb03316f412de4ee434ab9fc79e48aef1421d8c0b',
    'verify_employee_signature_input_proof': 'a00f29ec275cd032dcfed51ac8aaf079a5d70ee45a5a511a95b69fdc51f01990',
    'verify_focused_native_review_plan': 'ba402af2799a0b955ed7fee499a1632c2edbdd0ca2411b7d7fcc4bb098756e44',
})

HISTORY = '044ba3eb563b3d6fce9d1e94d7c8136887da2d46ef0a018b3a2570cf2f032455'
OLD = MappingProxyType({
    'metadata': ('metadata_proof', 'verify_employee_metadata_proof', '11',
                 '2bc98b97de2b8a9622a38222635442e8958699252737168640b1fe254eb4fdb8'),
    'pagination': ('validator', 'verify_employee_pagination_focused', '12',
                   'd1c28a01d050e9fbaefcef7d0450892a39233cdfb251be82f5f99fbcdf9bbb21'),
})
META = 'verify_employee_metadata_proof'
ADDRESS = 'verify_employee_address_input_proof'
SIGNATURE = 'verify_employee_signature_input_proof'
COMMON = ('employee_artifact_transport_profile', 'employee_dependency_profile', META)
BASE = ('qualify_pagination_candidate', 'employee_net11_successor_v3', 'reviewed_pins',
        'verify_focused_native_review_plan')
OVERLAY = 'qualify_historical_serviced_baseline'
BCL = 'qualify_historical_bcl_serviced_baseline'
BCL_PROJECT = 'src/' + DEFAULTS + '/' + DEFAULTS + '.csproj'
BCL_ID = '8938676ca6848677628fc11fccd78774c2732a991e7f8d166f8440e448093d4a'
PREFIX = '.employee-dependency-main5f-'


@dataclass(frozen=True)
class Load:
    task: str  # Task.provenance_sha256, including for the direct interpreter
    name: str  # actual executing Python module name
    path: Path
    source: bytes


@dataclass(frozen=True)
class Helper:
    task: str
    cwd: Path
    argv: tuple[str, ...]
    stdout: bytes
    stderr: bytes


@dataclass(frozen=True)
class Projection:
    task: str
    root: Path
    opened_ns: int
    removed_ns: int
    inventory_sha256: str


@dataclass(frozen=True)
class Configuration:
    """Authenticated projection of the exact operation's separate complete host records."""
    operation_sha256: str
    transient_policy_sha256: str
    python_sha256: str
    python_configuration_sha256: str
    runtime_files_sha256: str
    diagnostics_sha256: str
    unexpected_diagnostics: tuple[str, ...]
    wrapper_executable: str | None
    imports: tuple[Load, ...]
    helpers: tuple[Helper, ...]
    projections: tuple[Projection, ...]


def configuration_bytes(config):
    return canonical(_plain(config))


def _name(path, parent, prefix):
    return (isinstance(path, Path) and path.parent == parent and path.name.startswith(prefix)
            and len(path.name) > len(prefix) and path.name not in ('.', '..')
            and not any(c in path.name for c in '\n\r\0'))


def _projection(layout, parts, rows):
    require(type(rows) is tuple and len(rows) == sum(n for _, n in parts), 'historical projections')
    locations = []
    pos = 0
    for task, count in parts:
        end = task.born_ns
        for view in rows[pos:pos + count]:
            require(type(view) is Projection and view.task == task.provenance_sha256
                    and _name(view.root, layout.predecessor.parent, PREFIX)
                    and type(view.opened_ns) is type(view.removed_ns) is int
                    and end <= view.opened_ns < view.removed_ns <= task.exited_ns
                    and view.inventory_sha256 == HISTORY, 'temporary predecessor identity or cleanup')
            end = view.removed_ns
            locations.append(view.root)
        pos += count
    require(not any(p.name.startswith(PREFIX) for p in layout.predecessor.parent.iterdir()),
            'unreleased historical projection')
    return locations


def _scripts(data):
    # Read literals only from the exact original, preserving unittest method order.
    require(digest(data) == PINS['test_historical_servicing_overlay'], 'overlay test source')
    cls, = (node for node in ast.parse(data).body if isinstance(node, ast.ClassDef))
    tests = sorted((n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name.startswith('test_')),
                   key=lambda n: n.name)
    for test in tests:
        call, = (n for n in ast.walk(test) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                 and n.func.attr == 'isolated')
        lanes = ('metadata', 'address', 'signature') if isinstance(call.args[0], ast.Name) else (call.args[0].value,)
        for lane in lanes:
            yield lane, call.args[1].value


def _overlay(layout, command, tasks, helpers, data, require_file, direct_image):
    scripts = tuple(_scripts(data))
    require(len(helpers) == len(scripts) == 6, 'exact servicing helpers')
    choices = {str(layout.python.path), *(str(root / 'python3') for root in command.path)}
    for task, item, (lane, tail) in zip(tasks, helpers, scripts, strict=True):
        require(len(item.argv) == 4 and item.argv[1:3] == ('-B', '-c')
                and item.argv[0] == helpers[0].argv[0] and item.argv[0] in choices
                and Path(item.argv[0]).resolve(strict=True) == layout.python.path
                and task.executable == command.program and task.image == direct_image
                and len(item.argv[-1]) < 32768 and not item.stdout, 'unreviewed Python helper')
        text = item.argv[-1]
        try:
            statement = ast.parse(text).body[3]
            baseline = Path(statement.value.args[0].value)
        except (SyntaxError, ValueError, TypeError, AttributeError, IndexError, RecursionError):
            require(False, 'invalid servicing helper expression')
        require(_name(baseline.parent, layout.scratch, 'tmp') and baseline.name == 'baseline',
                'servicing helper baseline')
        expected = ('from pathlib import Path\nimport qualify_historical_serviced_baseline as q\n'
                    f'source=Path({str(layout.predecessor)!r})\nbase=Path({str(baseline)!r})\n'
                    f'lane={lane!r}\n' + tail)
        require(text == expected, 'servicing helper arguments or lane')
        require_file(task, layout.controls, BASE + (OVERLAY,))
        extra = {'metadata': (), 'address': (ADDRESS,), 'signature': (ADDRESS, SIGNATURE)}
        require_file(task, layout.predecessor / 'scripts', COMMON + extra[lane])


def _bcl(layout, command, tools, tasks, helpers):
    raw = read_exact(layout.dependency / DEFAULTS / BCL_PROJECT)
    require(digest(raw) == BCL_ID and len(raw) == 3216, 'historical Defaults preimage')
    calls = []
    for repo, key in ((DEFAULTS, 'serviceDefaults'), (CONTRACTS, 'compatibilityContracts')):
        prefix = ('git', '-C', str(layout.dependency / repo))
        calls.append((prefix + ('rev-parse', 'HEAD'), (tools[key] + '\n').encode()))
        calls.append((prefix + ('status', '--porcelain', '--untracked-files=all'), b''))
        if repo == DEFAULTS:
            calls.append((prefix + ('show', 'HEAD:' + BCL_PROJECT), raw))
    require(len(helpers) == 10, 'original Git inventory for each BCL case')
    for task, item, (argv, stdout) in zip(tasks, helpers, calls * 2, strict=True):
        require(item.argv == argv and item.stdout == stdout
                and task.image == _resolve('git', task.executable, command.path), 'Git helper or BCL source')


def _fixtures(layout, direct, loads):
    # test_employee_dependency_profile.py makes two independent source copies.
    addresses = [row for row in loads if row.name == '_dependency_address_current']
    signatures = [row for row in loads if row.name == '__main__' and row.path.stem == SIGNATURE]
    require(len(addresses) == 2 and len(signatures) == 1, 'dependency scratch imports')
    roots = set()
    for row in addresses + signatures:
        root = row.path.parents[2]
        stem = ADDRESS if row.name == '_dependency_address_current' else SIGNATURE
        require(row.task == direct.provenance_sha256 and _name(root, layout.scratch, 'employee-dependency-control-')
                and row.path == root / 'source/scripts' / (stem + '.py')
                and digest(row.source) == PINS[stem] and not root.exists(), 'dependency fixture import')
        if stem == SIGNATURE:
            require(root in roots, 'signature loader did not use address delegate copy')
        roots.add(root)
    require(len(roots) == 2, 'duplicate temporary source')
    return addresses + signatures


def transient_policy(command, layout):
    """Pre-dispatch limit for a host-enforced private view. Never make review itself writable."""
    label = command.label
    history = {f'control/historical/{lane}/{step}/0' for lane in ('metadata', 'address', 'signature')
               for step in (79, 90)}
    current = {'control/' + slot + '/' + str(i) for slot in (
        'dependency', 'metadata/62/metadata', 'address/54/address', 'signature/172/signature') for i in (0, 1)}
    current.update(('control/metadata/63/pagination/0', 'control/pagination/51/pagination/0'))
    require(label in history | current and command.cwd == (layout.controls if label in history
            else layout.predecessor) and layout.predecessor.name == 'employee-net10-predecessor'
            and layout.predecessor.parent.name == 'review', 'original control locations')
    count = 18 if label.endswith('/79/0') else 2 if label.startswith(
        ('control/metadata/', 'control/pagination/')) else 0
    return canonical(dict(kind='employee-temporary-projection-v1', label=label,
                          root=str(layout.predecessor.parent) if count else None,
                          prefix=PREFIX if count else None, count=count, cleanupRequired=True,
                          inventorySha256=HISTORY if count else None))


def check_inputs(call, layout, tools, observation, config):
    """Check the independently captured file, task and configuration ledger. Never load subject code."""
    command = observation.command
    require(type(config) is Configuration and config.operation_sha256 == observation.arm.operation_sha256
            and config.python_sha256 == command.program.sha256
            and config.transient_policy_sha256 == digest(transient_policy(command, layout))
            and config.unexpected_diagnostics == ()
            and type(config.imports) is type(config.helpers) is type(config.projections) is tuple,
            'control configuration, transient policy or diagnostics')
    _hash(config.python_configuration_sha256, config.runtime_files_sha256, config.diagnostics_sha256)
    require(digest(configuration_bytes(config)) == observation.configuration_sha256,
            'unregistered loaded configuration')
    interpreter = str(layout.python.path) if call.key == 'dependency' else None
    require(config.wrapper_executable == interpreter, 'original dependency interpreter')
    direct, *tasks = observation.tasks
    helpers = config.helpers
    require(len(tasks) == len(helpers), 'helper inventory')
    last = direct.born_ns
    for task, item in zip(tasks, helpers, strict=True):
        require(type(item) is Helper and item.task == task.provenance_sha256
                and task.parent == (direct.pid, direct.birth_ticks) and task.status == 0
                and last <= task.born_ns <= task.exited_ns <= direct.exited_ns
                and item.cwd == command.cwd and type(item.argv) is tuple
                and all(type(t) is str for t in item.argv)
                and type(item.stdout) is type(item.stderr) is bytes and not item.stderr,
                'unattributed helper, scope, exit or diagnostics')
        last = task.exited_ns
    seen = []
    for item in config.imports:
        require(type(item) is Load and type(item.name) is str and type(item.source) is bytes
                and type(item.task) is str and isinstance(item.path, Path) and item.path.is_absolute()
                and '..' not in item.path.parts, 'original loaded Python source')
        seen.append(item)
    required = []

    def require_file(task, folder, names):
        for name in names:
            path = folder / (name + '.py')
            data = read_exact(path)
            require(digest(data) == PINS[name], 'imported source identity')
            required.append(Load(task.provenance_sha256, name, path, data))

    historical = call.key.startswith('historical/')
    modules = {}
    for relative, pin in call.modules.items():
        path = command.cwd / (Path(relative).name if historical else relative)
        data = read_exact(path)
        require(digest(data) == pin == PINS[path.stem], 'declaring file')
        name = '__main__' if relative == call.script else path.stem
        required.append(Load(direct.provenance_sha256, name, path, data))
        modules[relative] = data
    family = call.key.rsplit('/', 1)[-1]
    if historical:
        require_file(direct, layout.controls, BASE + ((OVERLAY,) if family == '79' else (BCL,)))
        if family == '79':
            _overlay(layout, command, tasks, helpers, next(iter(modules.values())), require_file, direct.image)
            _projection(layout, [(task, 3) for task in tasks], config.projections)
        else:
            _bcl(layout, command, tools, tasks, helpers)
            _projection(layout, [], config.projections)
    else:
        require(not tasks, 'unexpected control helper')
        extra = {'address': (ADDRESS,), 'signature': (ADDRESS, SIGNATURE)}
        require_file(direct, layout.predecessor / 'scripts', COMMON + extra.get(family, ()))
        if family in ('metadata', 'pagination', 'dependency'):
            required.extend(_fixtures(layout, direct, seen))
        if family in OLD:
            _, history = _projection(layout, [(direct, 2)], config.projections)
            alias, stem, number, pin = OLD[family]
            archive = layout.predecessor / 'scripts/dependency-predecessors' / ('main5f-' + number + '.bin')
            data = read_exact(archive)
            require(digest(data) == pin, 'archived reader')
            required.append(Load(direct.provenance_sha256, alias, history / 'scripts' / (stem + '.py'), data))
        else:
            _projection(layout, [], config.projections)
    require(Counter(seen) == Counter(required), 'missing, additional or substituted import')
    return modules
