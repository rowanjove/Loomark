import asyncio
from typing import Optional

_main_loop: Optional[asyncio.AbstractEventLoop] = None


def set_main_loop(loop: asyncio.AbstractEventLoop) -> None:
    global _main_loop
    _main_loop = loop


def get_main_loop() -> Optional[asyncio.AbstractEventLoop]:
    return _main_loop


def spawn_coro(coro):
    """Schedule a coroutine on the engine's main event loop.

    Works from async request handlers and from sync threadpool endpoints.
    """
    try:
        loop = asyncio.get_running_loop()
        return loop.create_task(coro)
    except RuntimeError:
        loop = _main_loop
        if loop is None or not loop.is_running():
            coro.close()
            raise RuntimeError("引擎事件循环尚未启动")
        return asyncio.run_coroutine_threadsafe(coro, loop)
