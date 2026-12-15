"""Inventory regular files and index Python syntax without importing a project."""
import ast
import hashlib
import json
import subprocess
import sys
from pathlib import Path, PurePosixPath

NODES = {ast.ClassDef:'class',ast.FunctionDef:'def',ast.AsyncFunctionDef:'async',
         ast.If:'condition',ast.While:'loop',ast.For:'loop',ast.Try:'try',
         ast.Match:'match',ast.TryStar:'try_star',ast.AsyncFor:'async_for',ast.AsyncWith:'async_with',
         ast.ExceptHandler:'handler',ast.Raise:'raise',ast.With:'with',
         ast.Call:'call',ast.Import:'import',ast.ImportFrom:'import',ast.Return:'return'}

def record(raw, name):
    item = {'digest':hashlib.sha256(raw).hexdigest(),'bytes':len(raw),
            'lines':len(raw.splitlines()),'events':[]}
    if not name.endswith('.py'):
        return item
    try:
        tree=ast.parse(raw)
        for node in ast.walk(tree):
            kind=NODES.get(type(node))
            if not kind:
                continue
            label=getattr(node,'name','')
            if kind=='call':
                label=ast.unparse(node.func)
            if kind=='import':
                label=ast.unparse(node)
            event=dict(kind=kind,label=label,line=node.lineno,end=node.end_lineno)
            if isinstance(node,(ast.If,ast.While)):
                event['predicate']=ast.unparse(node.test)
            if isinstance(node,ast.Match):
                event['subject']=ast.unparse(node.subject)
                event['cases']=[{'pattern':ast.unparse(case.pattern),
                                 'guard':ast.unparse(case.guard) if case.guard else None}
                                for case in node.cases]
            if kind=='handler':
                event['exception']=ast.unparse(node.type) if node.type else '*'
            item['events'].append(event)
        item['events'].sort(key=lambda e:e['line'])
    except (SyntaxError,ValueError,RecursionError,UnicodeError) as ex:
        item['error']=str(ex)
    return item

def scan(root):
    root=Path(root)
    result={}
    for p in sorted(root.rglob('*')):
        name=p.relative_to(root).as_posix()
        if p.is_symlink():
            result[name]={'error':'symbolic link'}
        elif p.is_file():
            result[name]=record(p.read_bytes(),name)
    return result

def inventory(repo,sha,gitdir):
    def git(*args):
        return subprocess.check_output(['git',f'--git-dir={gitdir}',*args])
    if git('rev-parse','HEAD').decode().strip()!=sha:
        raise ValueError('wrong source SHA')
    records={}
    for row in git('ls-tree','-rz','HEAD').split(b'\0'):
        if not row:
            continue
        meta,filename=row.split(b'\t',1)
        mode,kind,oid=meta.decode().split()
        path=filename.decode()
        if mode not in ('100644','100755') or kind!='blob':
            records[path]={'error':'unsupported Git entry'}
            continue
        raw=git('cat-file','blob',oid)
        records[path]=dict(record(raw,path),oid=oid)
    return dict(repo=repo,sha=sha,files=records)

if __name__=='__main__':
    slug,gitdir,output=sys.argv[1:]
    pins=json.loads(Path(__file__).with_name('pins.json').read_text())
    data=inventory(*pins[slug],gitdir)
    Path(output).write_text(json.dumps(data,sort_keys=True,indent=2)+'\n',encoding='utf8')
