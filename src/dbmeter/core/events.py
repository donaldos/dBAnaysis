"""단순 동기 이벤트 버스."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

logger = logging.getLogger(__name__)


class EventBus[T]:
    """구독자 목록에 이벤트를 동기 전달한다.

    publish()는 처리 워커 스레드에서 호출되므로 구독자는 빠르게 반환해야 한다
    (UI는 Qt Signal로 넘기고 끝낸다). 한 구독자의 예외가 다른 구독자를 막지 않는다.
    """

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._handlers: tuple[Callable[[T], None], ...] = ()

    def subscribe(self, handler: Callable[[T], None]) -> Callable[[], None]:
        """구독하고, 구독 해제 함수를 반환한다."""
        with self._lock:
            self._handlers = (*self._handlers, handler)

        def unsubscribe() -> None:
            with self._lock:
                self._handlers = tuple(h for h in self._handlers if h is not handler)

        return unsubscribe

    def publish(self, event: T) -> None:
        handlers = self._handlers  # 불변 튜플 스냅샷: 발행 중 락 불필요
        for handler in handlers:
            try:
                handler(event)
            except Exception:
                logger.exception("이벤트 구독자 처리 중 오류")
