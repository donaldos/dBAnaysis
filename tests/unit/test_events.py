from __future__ import annotations

from dbmeter.core.events import EventBus


def test_publish_and_unsubscribe() -> None:
    bus = EventBus[int]()
    got: list[int] = []
    unsub = bus.subscribe(got.append)
    bus.publish(1)
    unsub()
    bus.publish(2)
    assert got == [1]


def test_failing_handler_does_not_block_others() -> None:
    bus = EventBus[int]()
    got: list[int] = []

    def boom(_: int) -> None:
        raise RuntimeError("x")

    bus.subscribe(boom)
    bus.subscribe(got.append)
    bus.publish(5)
    assert got == [5]
