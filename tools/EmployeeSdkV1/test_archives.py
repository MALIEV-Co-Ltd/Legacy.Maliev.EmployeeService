"""Retained source data and ephemeral isolated files. No genuine restore is emitted."""
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
import unittest
import zipfile

from tools.EmployeeExecutionV1.budget import canonical, digest, require
from tools.EmployeeExecutionV1.worker_restore import _package
from tools.EmployeeProtectedReceiptV2 import preflight as p
from tools.EmployeeSdkV1 import catalog, packages, signing


def claims(readers,window):
    result = dict(status='HOLD',runtimeQualified=False,executionGranted=False, SDKCommands=0,
                  installationPerformed=False,restoreVerified=False,signerAuthorityVerified=False,roles={})
    grouped = {}
    for role,source in (('current','packages'),('historical','historical')):
        ledger,meta = catalog.member_ledger(readers,role,window)
        print('archive',role,'full archived identity and ledger passed',flush=True)
        if role == 'current':
            catalog.inventory(Path('/sdk'),ledger,window)
            print('read-only 11.0.100 selected prior inventory passed',flush=True)
        root = Path('/input')/source
        facts,expanded = packages.signed_archives(readers,role,root,window)
        print('package identity, signature integrity and extracted maps',role,len(facts),flush=True)
        grouped[role] = facts
        result['roles'][role] = dict(
            sdk=meta['sdk'],runtime=meta['runtime'],archive=meta['sha256'],catalog=meta['catalog'],
            trustedBundles=meta['trustBundles'],members=meta['members'],priorInstalledInventoryCompared=role=='current',
            primaryCertificateCounts=Counter(x.primary_certificate_sha256 for x in facts.values()),
            packageCount=len(facts),archives={key:asdict(fact) for key,fact in sorted(facts.items())})
        if role == 'current':
            physical=p.decode(Path('/input/prior.json').read_bytes())['members']
            expected=packages.references(readers,False)
            selected={}
            for path,row in physical.items():
                name,version,member=path.split('/',2)
                k=name+'/'+version
                key,=[z for z in facts if z.lower()==k]
                selected.setdefault(key,set()).add(member)
                require(expanded[key][member]==row['sha256'],'wrong projected member')
            with TemporaryDirectory()as td:
                target=Path(td)/'packages'
                shutil.copytree(root,target)
                refused=[]
                for key,items in selected.items():
                    try:
                        _package(target,key,items,expected[key],True)
                    except FileNotFoundError:
                        refused.append(key)
                require(len(refused)==31,'originally incomplete package count')
                missing=[]
                for key in selected:
                    folder=target/key.lower()
                    source=folder/(key.lower().replace('/','.')+'.nupkg')
                    with zipfile.ZipFile(source)as z:
                        for member in selected[key]:
                            record=physical[key.lower()+'/'+member]
                            dest=folder/member
                            if not record['samePhysicalFile']:
                                require(not dest.exists(),'unexpected physical item')
                                data=z.read(member)
                                require(digest(data)==expanded[key][member],'unrecognized signed member')
                                dest.parent.mkdir(parents=True,exist_ok=True)
                                with dest.open('xb')as output:
                                    output.write(data)
                                missing.append(key.lower()+'/'+member)
                            require(digest(dest.read_bytes())==record['sha256'],'physical member drift')
                    _package(target,key,selected[key],expected[key],True)
                require(len(missing)==43 and sum(map(len,selected.values()))==344,'selected inventory')
                result['retainedInputs']=dict(physical=301,missing=sorted(missing),
                                              originallyIncomplete=sorted(refused),verifiedInScratch=344)
                print('344 selected and 43 exact omitted files passed',flush=True)
                # Complete the remaining non-selected archive inputs for package inventory testing only.
                for key,files in expanded.items():
                    path=target/key.lower()
                    with zipfile.ZipFile(path/(key.lower().replace('/','.')+'.nupkg'))as z:
                        names={n.lower()if n.endswith('.nuspec')else n:n for n in z.namelist()}
                        for n,sha in files.items():
                            dest=path/n
                            if not dest.exists():
                                data=z.read(names[n])
                                require(digest(data)==sha,'archive member identity')
                                dest.parent.mkdir(parents=True,exist_ok=True)
                                with dest.open('xb')as f:f.write(data)
                packages.expanded(target,facts,expanded,window)
                result['completeProjectedExpandedFiles']=sum(len(v)+3 for v in expanded.values())
                print('complete package inventory passed',flush=True)
    names=set(grouped['current'])&set(grouped['historical'])
    require(len(names)==72 and all(grouped['current'][k]==grouped['historical'][k] for k in names),
            'shared package identity')
    result['sharedPackageCount']=len(names)
    print(canonical(result).decode(),flush=True)
