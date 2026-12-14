"""Keyboard media keys (Play/Pause, Next, Previous, Stop) while TekCast is in the background (Windows).

Uses the Windows RegisterHotKey function on TekCast's own window, through ctypes (no extra packages). If another
program already owns a key (for example a music app), Windows says no and TekCast simply leaves that key alone.
Turn it off in Settings > Playback. While TekCast has focus, Qt's own key handling works on every system."""
from __future__ import annotations

import ctypes
import sys

WM_HOTKEY = 0x0312
VK = {0xB3: "play_pause", 0xB0: "next", 0xB1: "prev", 0xB2: "stop"}
BASE_ID = 0x7C40                      # our hotkey ids: BASE_ID + n


class GlobalMediaKeys:
    def __init__(self):
        self.hwnd = 0
        self.ids: dict[int, str] = {}
        self.failed: list[str] = []

    @property
    def supported(self) -> bool:
        return sys.platform == "win32"

    @property
    def active(self) -> bool:
        return bool(self.ids)

    def register(self, hwnd: int) -> list[str]:
        """Claim the keys for this window. Returns the names Windows refused."""
        if not self.supported or self.active:
            return self.failed
        user32 = ctypes.windll.user32
        self.hwnd, self.failed = hwnd, []
        for n, (vk, name) in enumerate(VK.items()):
            hid = BASE_ID + n
            if user32.RegisterHotKey(ctypes.c_void_p(hwnd), hid, 0x4000, vk):   # MOD_NOREPEAT
                self.ids[hid] = name
            else:
                self.failed.append(name)
        return self.failed

    def unregister(self) -> None:
        if not self.supported or not self.ids:
            self.ids = {}
            return
        user32 = ctypes.windll.user32
        for hid in list(self.ids):
            user32.UnregisterHotKey(ctypes.c_void_p(self.hwnd), hid)
        self.ids = {}

    def action_for(self, event_type, message) -> str:
        """The action for a native Windows message, or '' when it isn't one of our hotkeys."""
        if not self.ids:
            return ""
        et = bytes(event_type) if not isinstance(event_type, (bytes, str)) else event_type
        if (et.decode() if isinstance(et, bytes) else et) not in ("windows_generic_MSG", "windows_dispatcher_MSG"):
            return ""
        from ctypes import wintypes
        try:
            msg = wintypes.MSG.from_address(int(message))
        except (TypeError, ValueError):
            return ""
        if msg.message != WM_HOTKEY:
            return ""
        return self.ids.get(int(msg.wParam), "")
