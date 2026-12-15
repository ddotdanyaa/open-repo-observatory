"""Pinned, offline function tests. Never import the upstream packages."""
import ast, hashlib, json, time, unittest
from pathlib import Path
from unittest.mock import Mock, patch
from types import SimpleNamespace as NS, MethodType
from check_supervisor import Observations

class Stop(Exception): pass
measure={}
def extract(file,digest,cls,methods,disable=False):
    data=Path(file).read_bytes()
    if hashlib.sha256(data).hexdigest()!=digest:raise ValueError(file)
    tree=ast.parse(data)
    node=next(c for c in tree.body if isinstance(c,ast.ClassDef) and c.name==cls)
    tests=[f for f in node.body if isinstance(f,ast.FunctionDef) and f.name in methods]
    assert len(tests)==len(methods)
    if disable:
        guard=next(x for f in tests for x in ast.walk(f) if isinstance(x,ast.If) and x.lineno==disable)
        guard.test=ast.copy_location(ast.Constant(False),guard.test)
    env=dict(StepOutput=NS,TotalCostLimitExceededError=Stop,LimitsExceeded=Stop,time=time)
    exec(compile(ast.Module(body=tests,type_ignores=[]),file,'exec'),env)
    return env

class Experiment(unittest.TestCase):
    def test_restart(self):
        begin=extract('swe.py','d6cdf7ac66a6509ceba08e3541b856f0734acf79f9a485ed8a6e2c72f0d211a8','RetryAgent',['_next_attempt'])['_next_attempt']
        restart=extract('environment.py','cc2631890aaba56a648a2bdeef6019b7c2f29a171daba6e704adbfb57ff99c7a','SWEEnv',['hard_reset'])['hard_reset']
        for fail in (False,True):
            events=[]
            def start():
                events.append('start')
                if fail:raise ConnectionError()
            env=NS(close=lambda:events.append('close'),start=start)
            env.hard_reset=MethodType(restart,env)
            obj=NS(_i_attempt=0,_env=env,_setup_agent=lambda:events.append('setup'))
            if fail:
                with self.assertRaises(ConnectionError):begin(obj)
            else:begin(obj)
            self.assertEqual(events,['close','start']+([] if fail else ['setup']))
            self.assertEqual(obj._i_attempt,1)
            measure['restart-'+str(fail)]=[obj._i_attempt,events]
    def test_actions(self):
        run=extract('mini.py','e8ef8aa365942d739c2ec5cb0879f60f377d2dc2de8ec670aaedf3bafb45a4c2','DefaultAgent',['execute_actions'])['execute_actions']
        for fail in (False,True):
            events=[]
            def execute(a):
                events.append(a)
                obj.cost=12
                if fail and a=='B':raise ConnectionError()
                return a
            obj=NS(env=NS(execute=execute),cost=9,config=NS(cost_limit=10),model=Mock(),add_messages=Mock(),get_template_vars=dict)
            obj.model.format_observation_messages.return_value=['ok']
            msg=dict(extra=dict(actions=['A','B','C']))
            if fail:
                with self.assertRaises(ConnectionError):run(obj,msg)
            else:run(obj,msg)
            self.assertEqual(events,['A','B'] if fail else ['A','B','C'])
            self.assertEqual(obj.add_messages.call_count,int(not fail))
            measure['actions-'+str(fail)]=[events,obj.add_messages.call_count]
    def test_swe(self):
        for cost,error,disabled,expected in [(11,None,0,'step'),(12,None,0,'submit'),(12,None,336,'step'),(1,ConnectionError,0,'submit'),(1,Stop,0,'stop')]:
            agent=Mock()
            agent.step.return_value='step'
            agent.step.side_effect=error
            agent.attempt_autosubmission_after_error.return_value='submit'
            obj=NS(_agent=agent,logger=Mock(),config=NS(retry_loop=NS(cost_limit=10)),_total_instance_stats=NS(instance_cost=cost))
            env=extract('swe.py','d6cdf7ac66a6509ceba08e3541b856f0734acf79f9a485ed8a6e2c72f0d211a8','RetryAgent',['step'],disabled)
            try:result=env['step'](obj)
            except Stop:result='stop'
            self.assertEqual(result,expected)
            self.assertEqual(agent.step.call_count,int(not (cost==12 and not disabled)))
            self.assertEqual(agent.attempt_autosubmission_after_error.call_count,int(expected=='submit'))
            measure[f'swe-{cost}-{error.__name__ if error else "ok"}-{disabled}']=[result,agent.step.call_count,agent.attempt_autosubmission_after_error.call_count]
    def test_mini(self):
        for cost,disabled,charge,expected in [(10,0,2,0),(10,132,2,1),(9,0,2,1),(9,0,None,1)]:
            env=extract('mini.py','e8ef8aa365942d739c2ec5cb0879f60f377d2dc2de8ec670aaedf3bafb45a4c2','DefaultAgent',['step','query'],disabled)
            m=Mock()
            m.query.return_value={'extra':{'cost':charge}} if charge else {}
            obj=NS(config=NS(step_limit=0,cost_limit=10,wall_time_limit_seconds=0),cost=cost,n_calls=0,
                   model=m,add_messages=Mock(),messages=[],execute_actions=Mock())
            obj.query=MethodType(env['query'],obj)
            def step():
                try:env['step'](obj)
                except Stop:return 'blocked'
                return 'ran'
            first=step()
            self.assertEqual((m.query.call_count,obj.execute_actions.call_count),(expected,expected))
            self.assertEqual(first,'ran' if expected else 'blocked')
            second=step() if cost==9 else None
            if cost==9:self.assertEqual(second,'blocked' if charge else 'ran')
            self.assertEqual(obj.cost,cost+(charge or 0)*expected)
            measure[f'mini-{cost}-{charge}-{disabled}']=[first,second,obj.cost,m.query.call_count,obj.execute_actions.call_count]
    def test_partial(self):
        test=Observations('test_partial_loss')
        for disabled in (False,True):
            original=ast.get_source_segment
            def segment(code,node):
                text=original(code,node)
                guard='if is_token_limit_exceeded(e, configurable.research_model) or True:'
                self.assertEqual(text.count(guard),1)
                return text.replace(guard,guard.replace('or True','and False')) if disabled else text
            with patch.object(ast,'get_source_segment',segment):
                entered,done,r=test.exercise(['A','broken'])
            self.assertEqual((entered,done),(['A','broken'],['A']))
            self.assertEqual(r.goto,'supervisor' if disabled else 'END')
            self.assertNotIn('raw_notes',r.update)
            measure['research-'+str(disabled)]=[r.goto,done,sorted(r.update)]

if __name__=='__main__':
    status=unittest.main(exit=False,verbosity=2)
    if status.result.wasSuccessful():
        Path('behavior.json').write_text(json.dumps(measure,indent=2))
    raise SystemExit(not status.result.wasSuccessful())
