"""Non-activating SDK evidence adapter for an independently guarded WorkerLease."""
from time import monotonic_ns

from tools.EmployeeExecutionV1.binding import bind
from tools.EmployeeExecutionV1.budget import REQUESTS, canonical, digest, request as parse, require, schedule
from tools.EmployeeExecutionV1.child import Command, Process
from tools.EmployeeExecutionV1.material import ACTIONS, RECHECK, _within
from tools.EmployeeExecutionV1.material_files import inspect, root_id
from tools.EmployeeExecutionV1.worker import WorkerLease, _bounded
from tools.EmployeeExecutionV1.worker_evidence import evidence, projects
from tools.EmployeeProtectedReceiptV2 import preflight as p
from .catalog import inventory, member_ledger
from .configuration import configuration, fresh_outputs
from .observations import (SourcePolicy, _sha, check_configurations, check_loads, check_signatures,
                           process_join, sdk_configuration_digest)
from .packages import expanded, signed_archives
from .restore import asset_map, restore_output
from .version import _process, _outer, version_result


def binary_outputs(layout,tfm,configurations):
    output = {}
    api = p.SERVICE + 'Api'
    paths = projects(layout.build,layout.dependency)
    require(set(configurations)==set(paths),'project output inventory')
    for name,project in paths.items():
        configuration = configurations[name]
        require(configuration in ('Release','Debug') and
                (not name.startswith(p.SERVICE) or configuration=='Release'),'build configuration')
        folder = project.parent/'bin'/configuration/tfm
        for suffix in ('.dll','.pdb'):
            path = folder/(name+suffix)
            value = p.read_file(path,64*p.MIB)
            require(value.startswith(b'MZ' if suffix=='.dll' else b'BSJB'), 'assembly or portable symbols')
            output[str(path)] = digest(value)
    root = paths[api].parent
    folder = 'compiler-evidence/'+api+'/'
    pdb = api+'.pdb'
    expected = {folder+pdb:output[str(root/'bin/Release'/tfm/pdb)]}
    files = list((root/'obj').rglob('OpenApiXmlCommentSupport.generated.cs'))
    require(len(files)<=1,'ambiguous generated API evidence')
    if files:
        expected[folder+files[0].name] = digest(p.read_file(files[0],4*p.MIB))
    raw,_,_ = inspect(layout.compiler,set(expected))
    require({n:digest(v) for n,v in raw.items()}==expected,'compiler proof destination')
    return dict(pairs=output,compilerCopies=expected)


class SdkPreflight:
    """One-use comparisons only. The enrolled manager still owns independent custody and every decision."""
    def __init__(self, lease, *, request, event, policy):
        require(type(lease) is WorkerLease and type(request) is bytes and digest(request) in REQUESTS.values()
                and type(policy) is SourcePolicy and type(event) is dict,'worker input')
        _sha(policy.policy_sha256,policy.sdk_custody_sha256,policy.signing_policy_sha256,policy.source_policy_sha256)
        ctx, = [k for k,v in REQUESTS.items() if v==digest(request)]
        self._r = parse(request,*ctx)
        require(self._r==lease._r and lease._request==digest(request)
                and canonical(lease._event)==canonical(event),'worker, proposal or event mismatch')
        self.lease,self.layout,self.policy,self.key = lease,lease.layout,policy,lease.key
        self._request,self._event = digest(request),event.copy()
        self._role,self._lane = self.key.split('/')
        self._profile = self._r['dependencies']['profiles'][self._role]
        self._actions = {piece.label:piece for piece in schedule(self._r['selectedPlan'],self.key)}
        self._steps = ('prepare','sdk-version','before/restore','restore','before/build','build',
                       'before/audit','audit','validate-audit')
        self._failed,self._last,self._active = False,0,None
        self._receipts,self._ids,self._operations = [],set(),set()
        self._restore = self._built = None
        self._config = None

    @property
    def observations(self):
        return tuple(self._receipts)

    @property
    def complete(self):
        return not self._failed and len(self._receipts)==len(self._steps)

    def _enter(self, label, window):
        require(not self._failed, 'earlier SDK observation failed')
        self._failed = True
        require(len(self._receipts)<len(self._steps) and label==self._steps[len(self._receipts)]
                and self.layout==self.lease.layout and self.key==self.lease.key and self._r==self.lease._r
                and self.lease._event==self._event, 'SDK lifecycle or subject drift')
        name = 'pre-sdk' if label in ('prepare','sdk-version') else label.removeprefix('before/')
        _bounded(self._actions[name],window)
        if label=='prepare' or label.startswith('before/') or label=='validate-audit':
            require(window.start>=self._last and self._active is None,'overlapping SDK observations')
            self._active = window
        else:
            require(window is self._active,'original step window required')

    def _note(self,label,window,**details):
        result = canonical(evidence('sdk-preflight-comparison',operation=label,key=self.key,
                    request_sha256=self._request,event=digest(canonical(self._event)),policy=self.policy.policy_sha256,
                    previous=digest(self._receipts[-1]) if self._receipts else None,details=details))
        _within(window)
        self._last = monotonic_ns()
        if label!='prepare' and not label.startswith('before/'):
            self._active = None
        self._receipts.append(result)
        self._failed = False
        return result

    def _position(self,label):
        require(self.lease.material.observations and
                p.decode(self.lease.material.observations[-1])['operation']==label,'wrong source position')

    def _profile_now(self,window,*,require_user):
        current = configuration(self.key,self.layout,self._profile,require_user=require_user)
        if self._config is not None:
            require(self._config.items()<=current.items(),'source or profile changed')
        self._config = current
        require(self._inventory==inventory(self.layout.dotnet.path.parent,self._ledger,window),
                'selected SDK changed')
        return current

    def prepare(self,window):
        self._enter('prepare',window)
        self._position(ACTIONS[-1] if self._role=='historical' else RECHECK)
        _outer(window)
        fresh_outputs(self.layout)
        require(not any(self.layout.home.iterdir()) and not any(self.layout.scratch.iterdir()),
                'carry-over storage in initial SDK profile')
        root = self.layout.dotnet.path.parent
        require(root.name and self.layout.dotnet.path==root/'dotnet', 'SDK launcher name')
        isolated = (self.policy.prior_assets, root, self.layout.predecessor.parent,self.layout.temp,
                    self.layout.home,self.layout.packages,self.layout.evidence,self.layout.compiler,
                    self.layout.parser_owner)
        require(len(set(map(root_id,isolated)))==len(isolated) and
                all(not a.is_relative_to(b) for a in isolated for b in isolated if a!=b),'SDK root overlap')
        self._ledger,self._meta = member_ledger(self.lease.readers,self._role,window)
        require(self._meta['fingerprint']['dotnet']==self.layout.dotnet.sha256,'selected SDK launcher')
        self._inventory = inventory(root,self._ledger,window)
        self._config = configuration(self.key,self.layout,self._profile,require_user=False)
        return self._note('prepare',window,archive=self._meta,inventory=self._inventory,
                          policyCustody=self.policy.sdk_custody_sha256,configurations=self._config)

    def _join(self,process,identity,observation,window):
        label = process.command.label
        tasks,operation = process_join(observation,identity,process,window,self._request,
                                      self.key,self._event,self.layout)
        require(identity not in self._ids and operation not in self._operations,'duplicate SDK observation')
        self._ids.add(identity)
        self._operations.add(operation)
        check_configurations(observation,self.policy,label,self.key,self.layout,self._config)
        loaded = check_loads(observation.files,tasks,self.layout,label,self._ledger,self._meta)
        return dict(receipt=identity,operation=operation,configuration=sdk_configuration_digest(observation),
                    loads=loaded,sourcePolicy=self.policy.source_policy_sha256)

    def version(self,process,identity,observation,window,child_window,*,guard_ns):
        self._enter('sdk-version',window)
        require(type(guard_ns) is int and self._last<=guard_ns, 'guard predates SDK preparation')
        result = version_result(self.lease,process,identity,window,child_window,guard_ns=guard_ns)
        self._version = digest(process.stdout)
        self._profile_now(window,require_user=False)
        joined = self._join(process,identity,observation,child_window)
        return self._note('sdk-version',window,versionResult=digest(result),observation=joined)

    def _retained(self,window):
        require(digest(p.read_file(self.layout.evidence/'sdk-version.txt',128))==self._version,
                'prior version bytes changed')
        if self._restore is not None:
            assets,inventory_sha = self._restore
            observed,_,_ = asset_map(self.lease.readers,self.key,self.layout,self.policy.prior_assets,window)
            require(observed==assets and inventory_sha==expanded(self.layout.packages,self._facts,
                                                                 self._members,window),'restore drift')
        if self._built is not None:
            require(binary_outputs(self.layout,self._profile['toolchain']['tfm'],self._configs)==self._built,
                    'changed compiler outputs')

    def before(self,command,window):
        label = command.label if type(command) is Command and type(command.label) is str else ''
        self._enter('before/'+label,window)
        self._position('guard/'+label)
        require(command==bind(self._r,self.key,self._actions[label],self.layout,self._event),'SDK descriptor changed')
        self._command = command
        profile = self._profile_now(window,require_user=label!='restore')
        self._retained(window)
        if label=='restore':
            fresh_outputs(self.layout)
        return self._note('before/'+label,window,configurations=profile,inventory=self._inventory)

    def inspect(self,process,identity,observation,window):
        label = process.command.label if type(process) is Process and type(process.command) is Command else ''
        self._enter(label,window)
        require(self._last<=process.started_ns and label in ('restore','build','audit'), 'stale SDK observation')
        _process(process,self._command,identity,window)
        raw = self.lease.inspect_sdk_output(process,window)
        observed = p.decode(raw)
        self._profile_now(window,require_user=True)
        self._retained(window)
        joined = self._join(process,identity,observation,window)
        if label=='restore':
            stream = restore_output(process.stdout,self.layout)
            files,selected,downloads = asset_map(self.lease.readers,self.key,self.layout,
                                                  self.policy.prior_assets,window)
            require(files==observed['details']['assets'],'changed restore assets')
            self._facts,self._members = signed_archives(self.lease.readers,self._role,self.layout.packages,window)
            signatures = check_signatures(observation.signing,self.policy,self._facts)
            full = expanded(self.layout.packages,self._facts,self._members,window)
            self._restore = files,full
            details = dict(assets=files,selected=sum(map(len,selected.values())),referenceDownloads=sorted(downloads),
                           fullInventory=full,signatureObservations=signatures,stream=stream)
        elif label=='build':
            self._configs = observed['details']['configurations']
            self._built = binary_outputs(self.layout,self._profile['toolchain']['tfm'],self._configs)
            details = self._built
        else:
            self._audit = identity,digest(process.stdout)
            details = dict(stream=self._audit[1],projects=observed['details']['projects'])
        return self._note(label,window,worker=digest(raw),observation=joined,comparison=details)

    def reread(self,window):
        self._enter('validate-audit',window)
        observed = self.lease.inspect_audit_output(window)
        require(p.decode(observed)['details']['sha256']==self._audit[1], 'audit stream changed')
        self._profile_now(window,require_user=True)
        self._retained(window)
        return self._note('validate-audit',window,process=self._audit[0],worker=digest(observed))
