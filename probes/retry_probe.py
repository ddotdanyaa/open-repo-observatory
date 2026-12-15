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

def test_logger_can_mask_original_error():
    class Broken:
        def warning(self,*a):
            raise RuntimeError('logger')
    for logger,error,n in [(Broken(),RuntimeError,1),(None,ValueError,3)]:
        effects=[]
        def f():
            effects.append('receipt')
            raise ValueError()
        with pytest.raises(error):
            retry_call(f,tries=3,logger=logger)
        assert effects==['receipt']*n

def test_final_failure_does_not_undo_writes():
    writes=[]
    def f():
        writes.append(1)
        raise ValueError()
    with pytest.raises(ValueError):
        retry_call(f,tries=2,logger=None)
    assert writes==[1,1]

def test_reverse_order_changes_effect_count():
    from ratelimit import limits,RateLimitException
    for outside in (True,False):
        calls=[]
        def f():
            calls.append(1)
            if len(calls)==1:
                raise ValueError()
            return 'ok'
        limit=limits(calls=1,period=10,clock=lambda:0)
        repeat=retry(tries=2,logger=None)
        if outside:
            assert limit(repeat(f))()=='ok'
            assert calls==[1,1]
        else:
            with pytest.raises(RateLimitException):
                repeat(limit(f))()
            assert calls==[1]

def test_before_and_after_binding():
    assert retry_call(lambda:3,fargs=0,tries=1)==3
    with pytest.raises(TypeError):
        retry_call(lambda:3,fargs=1,tries=0)
    calls=[]
    def body():
        calls.append(0)
        raise TypeError('inside')
    with pytest.raises(TypeError,match='inside'):
        retry_call(body,tries=2,logger=None)
    assert len(calls)==2

def test_deferred_results_are_not_retried():
    import asyncio
    calls=[]
    async def later():
        calls.append('async')
        raise OSError()
    def items():
        calls.append('generator')
        raise OSError()
        yield 1
    with pytest.raises(OSError):
        asyncio.run(retry_call(later,tries=2))
    with pytest.raises(OSError):
        next(retry_call(items,tries=2))
    assert calls==['async','generator']

def test_bad_delays_replace_failure():
    def fail():raise OSError()
    for bad in [(1,),[1,2]]:
        with pytest.raises(TypeError):
            retry_call(fail,tries=2,jitter=bad,logger=None)
    with pytest.raises(ValueError):
        retry_call(fail,tries=2,delay=-1,logger=None)
