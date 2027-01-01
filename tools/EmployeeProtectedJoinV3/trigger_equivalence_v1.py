"""Compare original Employee trigger obligations. Never subscribe to an event or approve equivalence."""
from dataclasses import dataclass
import re

from tools.EmployeeProtectedReceiptV2.preflight import canonical, closed, decode, require, same, sha
from .phase_receiver import plan


def projection(hold, method):
    """The original receipt pins the expected map digest. It establishes no new execution."""
    phases, exclusions = plan(hold)   # checks the exact #125 HOLD bytes
    value = decode(hold)
    data = value['executionProjection']
    closed(value['authority'])
    closed(data['authority'])
    require(value['status']=='HOLD' and value['nativeExecution'] is False and
            value['executionProjectionSha256']==sha(canonical(data)), 'original projection')
    require(type(method) is bytes and sha(method)==data['reviewMapSha256'], 'method identity')
    review = decode(method)
    require(sha(canonical(review['controls']['declaredCases']))==data['controls']['declarationsSha256'],
            'control identity')
    return data, review, phases, exclusions


@dataclass(frozen=True)
class Call:
    key: str
    origin: dict
    modules: dict
    names: tuple
    script: str | None = None

    def fingerprint(self):
        return sha(canonical(dict(key=self.key, origin=self.origin, modules=self.modules, names=self.names,
                                  script=self.script)))


def original_suite(data, review, key, origin, suite):
    suites = review['controls']['suites']
    group = suites[suite]
    names = list(group['direct'])
    modules = {group['file']:group['sha256']}
    for item in group['imports']:
        imported = suites[item['fromSuite']]
        modules[imported['file']] = imported['sha256']
        names.extend(imported['direct'])
    pinned = data['controls']['suites'][suite]
    require(len(set(names))==len(names)==pinned['invocations']
            and sha(canonical(sorted(names)))==pinned['declarationsSha256'], 'control roster')
    script = None if key=='dependency' else group['file']
    return Call(key, origin, modules, tuple(sorted(names)), script)


def reference_calls(data, review, event, branch):
    """The reference target is separate from any future qualification transport's event/ref."""
    require(event in ('push','pull_request') and type(branch) is str, 'unrecognized reference event')
    kind = 'push' if event=='push' else 'pullRequest'
    contexts = data['contexts']
    calls = {}
    for lane, info in contexts['focused'].items():
        if branch not in info[kind]:
            continue
        for row in info['originalSuites']:
            # The metadata job also calls pagination. A PR requires the separate pagination job too.
            key = f"{lane}/{row['line']}/{row['suite']}"
            origin = {k:info[k] for k in ('name','job','workflowId','path','sha256')}
            origin.update(line=row['line'], event=event, branch=branch)
            calls[key] = original_suite(data,review,key,origin,row['suite'])
            require(len(calls[key].names)==row['invocations'], 'original invocation count')
    require(calls and sum(len(c.names) for c in calls.values())==contexts['referenceInvocations'][kind],
            'nonmatching reference trigger')
    return calls


def additional_calls(data, review):
    """Separate discovery of the dependency suite and both service overlays per old job."""
    calls = {'dependency':original_suite(data,review,'dependency',
              {'source':review['controls']['application']['dependency']},'dependency')}
    servicing = data['controls']['servicingPerHistoricalJob']
    for lane in data['tracks']['historical']['jobs']:
        for path, row in sorted(servicing.items(),key=lambda v:v[1]['workflowLine']):
            key = f"historical/{lane}/{row['workflowLine']}"
            origin = dict(workflow=data['historicalWorkflowSha256'],line=row['workflowLine'],lane=lane,
                          declarations=row['tests'])
            module = path.split('/')[-1].removesuffix('.py')
            calls[key] = Call(key, origin, {path:row['sha256']}, tuple(sorted(module+'.'+n for n in row['tests'])))
    return calls


def compare_declarations(call, names):
    same(sorted(names),list(call.names),'control declarations')


def declaration_id(call, reported, source):
    """Match the observed unittest ID and declaring file to one exact source declaration."""
    require(type(source) is str and source in call.modules, 'unknown declaring file')
    require(type(reported) is str, 'missing reported case')
    module = source.rsplit('/',1)[-1].removesuffix('.py')
    observed, separator, suffix = reported.partition('.')
    expected = '__main__' if source == call.script else module
    require(separator and observed == expected, 'case origin')
    canonical_id = module + '.' + suffix
    require(canonical_id in call.names, 'unknown case')
    return canonical_id


def compare_case_rows(call, cases):
    require(type(cases) is list and len(cases)==len(call.names), 'control coverage')
    names = []
    for row in cases:
        require(type(row) is dict and set(row)=={'id','source','outcome'}
                and row['outcome']=='success', 'control outcome')
        names.append(declaration_id(call,row['id'],row['source']))
    compare_declarations(call,names)


def compare_call(call, payload):
    """Compare the observed unittest IDs and their declaring files, including imports."""
    require(type(payload) is dict and set(payload)=={'callSha256','modules','invocationSha256','exit','cases'},
            'control measurement shape')
    require(payload['callSha256']==call.fingerprint(), 'control origin')
    same(payload['modules'],call.modules,'control module digests')
    same(payload['exit'],0,'control process status')
    compare_case_rows(call,payload['cases'])
    token = payload['invocationSha256']
    require(type(token) is str and re.fullmatch('[a-f0-9]{64}',token) and token!='0'*64, 'invocation identity')
    return token


def compare_controls(calls, measurements):
    require(type(measurements) is dict and measurements.keys()==calls.keys(), 'exact control invocation set')
    seen = set()
    for key, call in calls.items():
        identity = compare_call(call, measurements[key])
        require(identity not in seen, 'reused control invocation')
        seen.add(identity)
