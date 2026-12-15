"""Exercise the pinned coordinator function with deterministic in-memory dependencies."""
import ast
import asyncio
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

SHA='1b7d2e80db9faa586165c60e09096dbbfd483a64'
DIGEST='af128d5d8773008d021b6ef7562e9fb90a45f7eb5e886483d1e6e835223275e0'
results={}

class Observations(unittest.TestCase):
    def exercise(self,names):
        entered=[]
        completed=[]
        caught=[]
        def detect(exc,model):
            caught.append(type(exc).__name__)
            return False
        class Worker:
            async def ainvoke(self,data,options):
                topic=data['research_topic']
                entered.append(topic)
                if topic=='broken':
                    await asyncio.sleep(0)
                    raise ConnectionError('controlled failure')
                completed.append(topic)
                return dict(compressed_research=topic,raw_notes=['note-'+topic])
        env=dict(Configuration=SimpleNamespace(from_runnable_config=lambda cfg:cfg),
                 END='END',Command=SimpleNamespace,ToolMessage=SimpleNamespace,asyncio=asyncio,
                 researcher_subgraph=Worker(),HumanMessage=SimpleNamespace,
                 is_token_limit_exceeded=detect,get_notes_from_tool_calls=lambda m:['previous'])
        raw=Path('donor/src/open_deep_research/deep_researcher.py').read_bytes()
        self.assertEqual(hashlib.sha256(raw).hexdigest(),DIGEST)
        source=raw.decode()
        func=next(node for node in ast.parse(source).body
                  if isinstance(node,ast.AsyncFunctionDef) and node.name=='supervisor_tools')
        self.assertEqual(func.lineno,225)
        exec('from __future__ import annotations\n'+ast.get_source_segment(source,func),env)
        cfg=SimpleNamespace(max_researcher_iterations=3,max_concurrent_research_units=2,research_model='test')
        calls=[dict(id=k,name='ResearchComplete' if k=='finish' else 'ConductResearch',
                    args=dict(research_topic=k)) for k in names]
        state=dict(supervisor_messages=[SimpleNamespace(tool_calls=calls)],research_brief='brief')
        result=asyncio.run(env['supervisor_tools'](state,cfg))
        results[self._testMethodName]=dict(entered=entered,completed=completed,goto=result.goto,
                                          update=result.update,caught=caught)
        self.assertEqual(caught,['ConnectionError'] if 'broken' in names else [])
        return entered,completed,result
    def test_control(self):
        _,done,r=self.exercise(['A','B'])
        self.assertEqual(done,['A','B'])
        self.assertEqual((r.goto,r.update['raw_notes']),('supervisor',['note-A\nnote-B']))
    def test_overflow(self):
        entered,_,r=self.exercise(['A','B','C'])
        self.assertEqual(entered,['A','B'])
        msg=r.update['supervisor_messages'][-1]
        self.assertEqual(msg.tool_call_id,'C')
        self.assertIn('Did not run',msg.content)
    def test_mixed_stop(self):
        entered,_,r=self.exercise(['A','finish'])
        self.assertEqual((entered,r.goto),([],'END'))
    def test_partial_loss(self):
        _,done,r=self.exercise(['A','broken'])
        self.assertEqual(done,['A'])
        self.assertEqual((r.goto,r.update),('END',{'notes':['previous'],'research_brief':'brief'}))

if __name__=='__main__':
    status=unittest.main(exit=False)
    Path('supervisor.json').write_text(json.dumps(dict(sha=SHA,digest=DIGEST,results=results),
                                                  default=vars,indent=2))
    raise SystemExit(not status.result.wasSuccessful())
