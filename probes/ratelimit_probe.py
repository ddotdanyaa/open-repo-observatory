from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
import pytest
from ratelimit import limits, rate_limited, sleep_and_retry, RateLimitException

def test_silent_refusal_and_success_return_same_value():
    calls=[]
    f=limits(calls=1,period=10,clock=lambda:0,raise_on_limit=False)(lambda:calls.append(1))
    assert f() is None and f() is None
    assert calls==[1]

def test_shared_alias_and_failed_call_consumes_slot():
    gate=rate_limited(calls=0, period=10,clock=lambda:0)
    @gate
    def fail():
        raise ValueError()
    with pytest.raises(ValueError):
        fail()
    with pytest.raises(RateLimitException) as exc:
        gate(lambda:True)()
    assert exc.value.period_remaining==10

def test_competing_callers_one_slot():
    f=limits(calls=1,period=10,clock=lambda:0,raise_on_limit=False)(lambda:1)
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert list(pool.map(lambda _:f(),range(24))).count(1)==1

def test_inner_exception_repeats_effect():
    writes=[]
    @sleep_and_retry
    def f():
        writes.append(1)
        if len(writes)==1:
            raise RateLimitException('inner',3)
        return 'ok'
    with patch('ratelimit.decorators.time.sleep') as pause:
        assert f()=='ok'
    assert writes==[1,1]
    pause.assert_called_once_with(3)

def test_default_clock_defect_at_pinned_commit():
    # Characterize the failed user path from the initial run. Not a product pass.
    calls=[]
    f=limits(calls=1)(lambda:calls.append(1))
    with pytest.raises(TypeError,match="unsupported operand type"):
        f()
    assert calls==[]

def test_separate_instances_have_separate_budget_with_numeric_clock():
    def service():return True
    assert all(limits(calls=1,clock=lambda:0)(service)() for i in range(2))

def test_double_clock_reset_boundary():
    t=[0]
    f=limits(calls=1,period=10,clock=lambda:t[0])(lambda:True)
    assert f()
    t[0]=9
    with pytest.raises(RateLimitException) as exc:
        f()
    assert exc.value.period_remaining==1
    t[0]=10
    assert f()

def test_two_functions_one_counter():
    gate=limits(calls=1,period=10,clock=lambda:0)
    assert gate(lambda:1)()==1
    with pytest.raises(RateLimitException):
        gate(lambda:2)()
