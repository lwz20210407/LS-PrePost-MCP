"""One noninteractive Windows desktop per explicitly requested graphics job."""

import ctypes
import os
import uuid
from contextlib import contextmanager


def _api():
    if os.name != "nt":
        raise RuntimeError("Private desktop graphics require Windows")
    api = ctypes.WinDLL("user32", use_last_error=True)
    api.CreateDesktopW.argtypes = [ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_uint32,
                                   ctypes.c_uint32, ctypes.c_void_p]
    api.CreateDesktopW.restype = ctypes.c_void_p
    api.CloseDesktop.argtypes = [ctypes.c_void_p]
    api.CloseDesktop.restype = ctypes.c_int
    return api


@contextmanager
def private_desktop():
    """Pass the new desktop only to the child. Never activate it or retry on the user's desktop."""
    api = _api()
    name = "LSPP_" + uuid.uuid4().hex
    # DESKTOP_READOBJECTS | DESKTOP_CREATEWINDOW | DESKTOP_WRITEOBJECTS.
    handle = api.CreateDesktopW(name, None, None, 0, 0x83, None)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        yield name
    finally:
        if not api.CloseDesktop(handle):
            raise ctypes.WinError(ctypes.get_last_error())
