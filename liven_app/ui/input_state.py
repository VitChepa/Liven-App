"""Состояние мыши и клавиш во всей системе — опросом, без глобальных хуков.

Так не нужны ни права «Мониторинг ввода» на Mac, ни низкоуровневые хуки на Windows.
"""
import ctypes
import sys
from typing import Set


class _Base:
    def left_down(self) -> bool:
        return False

    def modifiers(self) -> Set[str]:
        return set()

    def esc(self) -> bool:
        return False

    supported = False


class _Windows(_Base):
    supported = True

    def __init__(self):
        self.u = ctypes.windll.user32
        swapped = self.u.GetSystemMetrics(23)  # SM_SWAPBUTTON
        self.vk_left = 0x02 if swapped else 0x01

    def _down(self, vk: int) -> bool:
        return bool(self.u.GetAsyncKeyState(vk) & 0x8000)

    def left_down(self) -> bool:
        return self._down(self.vk_left)

    def modifiers(self) -> Set[str]:
        m = set()
        if self._down(0x10):
            m.add("shift")
        if self._down(0x11):
            m.add("ctrl")
        return m

    def esc(self) -> bool:
        return self._down(0x1B)


class _Mac(_Base):
    supported = True
    STATE = 0  # kCGEventSourceStateCombinedSessionState

    def __init__(self):
        q = ctypes.cdll.LoadLibrary("/System/Library/Frameworks/ApplicationServices.framework/ApplicationServices")
        q.CGEventSourceButtonState.restype = ctypes.c_bool
        q.CGEventSourceButtonState.argtypes = [ctypes.c_int32, ctypes.c_uint32]
        q.CGEventSourceFlagsState.restype = ctypes.c_uint64
        q.CGEventSourceFlagsState.argtypes = [ctypes.c_int32]
        q.CGEventSourceKeyState.restype = ctypes.c_bool
        q.CGEventSourceKeyState.argtypes = [ctypes.c_int32, ctypes.c_uint16]
        self.q = q

    def left_down(self) -> bool:
        return bool(self.q.CGEventSourceButtonState(self.STATE, 0))

    def modifiers(self) -> Set[str]:
        f = self.q.CGEventSourceFlagsState(self.STATE)
        m = set()
        if f & 0x20000:
            m.add("shift")
        if f & 0x40000:
            m.add("ctrl")
        return m

    def esc(self) -> bool:
        try:
            return bool(self.q.CGEventSourceKeyState(self.STATE, 53))
        except Exception:
            return False


def create() -> _Base:
    try:
        if sys.platform.startswith("win"):
            return _Windows()
        if sys.platform == "darwin":
            return _Mac()
    except Exception:
        pass
    return _Base()
