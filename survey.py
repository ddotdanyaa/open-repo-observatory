"""Fetch only public Git tree metadata for pinned candidates. No donor code execution."""
import collections
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys

def summarize(tree):
    files=tree['tree']
    if not files or len(files)!=len({x['path'] for x in files}):
        raise ValueError('empty or duplicate tree')
    blobs=[x for x in files if x['type']=='blob']
    tests=[x for x in blobs if re.search(r'(^|/)(tests?|specs?|__tests__)/|[._]test[.]|/test_',x['path'].lower())]
    return dict(state='inventory' if tree['truncated'] is False else 'incomplete',
                tree=tree['sha'],blobs=len(blobs),bytes=sum(x.get('size',0) for x in blobs),
                test_paths=len(tests),submodules=sum(x['type']=='commit' for x in files),
                extensions=collections.Counter(Path(x['path']).suffix.lower() for x in blobs).most_common(10))

def lookup(repo,sha):
    if not re.fullmatch(r'[A-Za-z0-9_-]+/[A-Za-z0-9_.-]+',repo) or not re.fullmatch('[a-f0-9]{40}',sha):
        raise ValueError('bad identity')
    def request(endpoint):
        data=subprocess.check_output(['gh','api','repos/'+repo+'/git/'+endpoint],timeout=45)
        return json.loads(data)
    commit=request('commits/'+sha)
    expected=commit['tree']['sha']
    tree=request('trees/'+expected+'?recursive=1')
    if commit['sha']!=sha or tree['sha']!=expected:raise ValueError('wrong tree')
    return summarize(tree)

if __name__=='__main__':
    items=json.loads(Path('targets.json').read_text())
    shard=int(sys.argv[1])
    rows=[]
    for repo,sha in items[shard::4]:
        try:
            row=lookup(repo,sha)
        except (ValueError,KeyError,subprocess.SubprocessError) as error:
            row=dict(state='error',reason=type(error).__name__)
        rows.append(dict(repo=repo,sha=sha,**row))
    Path('survey.json').write_text(json.dumps(rows,ensure_ascii=True,indent=2))
    if not rows or any(row['state']!='inventory' for row in rows):
        raise SystemExit(1)
