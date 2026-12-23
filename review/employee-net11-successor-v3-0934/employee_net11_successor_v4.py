"""Exact additive scanner-policy source admission proposal. No runtime grants.

Keep the v3 and historical validators immutable. Admit only the approved
scanner policy in addition to the entire pre-existing 224-row candidate.
"""
from pathlib import Path
import hashlib, json, os, tempfile, sys
from employee_net11_successor_v3 import (
    validate as validate_v3, require, read, parse, source_set, identity,
    METADATA_SHA256, PAGINATION_SHA256, GRANTS,
)
HERE = Path(__file__).resolve().parent
CANDIDATE = 'a3e1f2f25e04a642784bc8d' + '914aea3cd680fbfda'
EXCEPTION = {
    'path': '.gitleaksignore', 'mode': '100644', 'bytes': 1848,
    'blob': '0c9e6c4289dcde94d220e' + '40ad737a6898b180dc5',
    'sha256': 'e7ad5ff7ae0684ea7d1c13b55b423b49b4377c8f32adefe35bf03e565f34cdeb',
}
def validate(candidate, packet=HERE):
    root=Path(candidate).resolve(); packet=Path(packet).resolve()
    meta_raw=read(packet,'metadata-v3.json')
    require(hashlib.sha256(meta_raw).hexdigest()==METADATA_SHA256,'unreviewed v3 manifest')
    rows={r['path']:r for r in parse(meta_raw)['candidateRows']}
    require(len(rows)==224 and EXCEPTION['path'] not in rows, 'exact v3 inventory required')
    require(source_set(root)==set(rows)|{EXCEPTION['path']},'exact 225-path inventory required')
    path=EXCEPTION['path']
    raw=read(root,path)
    mode='100755' if (root/path).stat().st_mode & 0o100 else '100644'
    require(identity(path,raw,mode)==EXCEPTION,'exact approved thirteen-fingerprint exception required')
    lines=raw.decode('utf-8').splitlines()
    require(len(lines)==len(set(lines))==13 and all(x.strip()==x and x for x in lines),'exact exception roster required')
    with tempfile.TemporaryDirectory(prefix='employee-net11-v4-projection-') as td:
        projection=Path(td)
        for name in sorted(rows):
            data=read(root,name); target=projection/name
            target.parent.mkdir(parents=True,exist_ok=True); target.write_bytes(data)
            target.chmod(0o755 if (root/name).stat().st_mode & 0o100 else 0o644)
        v3=validate_v3(projection,packet)
        require(v3['candidateRows']==224 and v3['transforms']==14 and v3['historicalControls']==26 and v3['paginationRows']==88 and v3['grants']==GRANTS,'v3 admission refused')
        # Recheck full candidate to detect changes during projection.
        require(source_set(root)==set(rows)|{path},'candidate inventory changed during projection')
        for name in sorted(rows):
            require(read(root,name)==read(projection,name) and bool((root/name).stat().st_mode & 0o100)==bool((projection/name).stat().st_mode & 0o100),'candidate changed during projection: '+name)
        require(read(root,path)==raw and not ((root/path).stat().st_mode & 0o100),'exception changed during projection')
    return {'result':'proposed-v4-source-match-only','candidateCommit':CANDIDATE,'candidateRows':225,'approvedFingerprintCount':13,'exactV3':v3,'grants':GRANTS}
if __name__=='__main__':
    print(json.dumps(validate(Path(sys.argv[1])),sort_keys=True))
