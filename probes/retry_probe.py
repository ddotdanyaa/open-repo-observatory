from unittest.mock import patch
import pytest
from retry import retry_call, retry

def test_response_lost_after_effect():
    writes=[]
    def attempt():
        writes.append('same-order')
        if len(writes)==1:
            raise TimeoutError('reply lost')
        return 'ok'
    assert retry_call(attempt, exceptions=TimeoutError, tries=2, logger=None)=='ok'
    assert writes==['same-order','same-order']

def test_zero_tries_has_no_effect():
    writes=[]
    assert retry_call(lambda: writes.append(1), tries=0) is None
    assert writes==[]

def test_initial_delay_not_capped_then_jitter_capped():
    @retry(tries=3, delay=8, max_delay=2, jitter=(4,4),logger=None)
    def fail():
        raise OSError()
    with patch('retry.api.time.sleep') as sleep, pytest.raises(OSError):
        fail()
    assert [c.args for c in sleep.call_args_list]==[(8,),(2,)]

def test_other_exception_is_not_retried():
    hits=[]
    def fail():
        hits.append(0)
        raise ValueError()
    with pytest.raises(ValueError):
        retry_call(fail,exceptions=TimeoutError,tries=3)
    assert hits==[0]

def test_negative_limit_until_success():
    it=iter([False,False,True])
    def f():
        if not next(it):
            raise TimeoutError()
        return 42
    assert retry_call(f,tries=-2,logger=None)==42

def test_forwarding_after_error():
    received=[]
    def call(x,*,y):
        received.append((x,y))
        if len(received)==1:
            raise RuntimeError()
        return x+y
    assert retry_call(call,fargs=[3],fkwargs={'y':5},tries=2)==8
    assert received==[(3,5),(3,5)]

def test_tuple_without_cap():
    def fail():raise OSError()
    with patch('retry.api.time.sleep') as sleep, pytest.raises(OSError):
        retry_call(fail,tries=3,delay=1,backoff=2,jitter=(3,3),logger=None)
    assert [c.args for c in sleep.call_args_list]==[(1,),(5,)]
