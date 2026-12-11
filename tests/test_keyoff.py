import asyncio

from tune123.keyoff import KeyOffMonitor


def run(scenario):
    async def go():
        calls, counts = [], []
        m = KeyOffMonitor(lambda: calls.append("off"), counts.append, delay_s=3, tick_s=0.01)
        await scenario(m)
        return calls, counts, m
    return asyncio.run(go())


def test_shuts_down_after_delay():
    async def s(m):
        m.ignition(False)
        await asyncio.sleep(0.06)
    calls, counts, m = run(s)
    assert calls == ["off"] and counts == [3, 2, 1, 0] and m.fired


def test_key_back_on_cancels():
    async def s(m):
        m.ignition(False)
        await asyncio.sleep(0.015)
        m.ignition(True)
        await asyncio.sleep(0.05)
    calls, counts, m = run(s)
    assert calls == [] and counts[-1] is None and not m.fired


def test_repeated_off_events_do_not_restart_or_double_fire():
    async def s(m):
        m.ignition(False)
        await asyncio.sleep(0.012)
        m.ignition(False)                                  # bounce: ignored, countdown continues
        await asyncio.sleep(0.06)
        m.ignition(False)                                  # after firing: ignored
        await asyncio.sleep(0.03)
    calls, counts, _ = run(s)
    assert calls == ["off"] and counts == [3, 2, 1, 0]
