"""Windowless launcher for Tapo Visor PC using the official signed pythonw.exe.

Launches the local server and opens the app in Edge/Chrome app mode, applies
the custom CCTV surveillance-camera icon (web/app.ico) directly to the window
and Windows taskbar via Win32 APIs, and turns minimizing the window into a
compact always-on-top Picture-in-Picture window in the bottom-right corner.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
import webbrowser

BASE_DIR = Path(__file__).resolve().parent
ICON_PATH = BASE_DIR / "web" / "app.ico"
HOST = "127.0.0.1"
PORT = 8090
URL = f"http://{HOST}:{PORT}"
WINDOW_TITLE_MARKER = "Tapo Visor PC"

MINI_WIDTH = 460
MINI_HEIGHT = 290
MINI_MARGIN = 16
MUTEX_NAME = "Local\\TapoVisorPC_WindowWatcher"


def is_port_open(host: str, port: int) -> bool:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(0.35)
    try:
        return sock.connect_ex((host, port)) == 0
    except OSError:
        return False
    finally:
        sock.close()


def find_app_browser() -> str | None:
    pf86 = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    pf = os.environ.get("ProgramFiles", r"C:\Program Files")
    local_app = os.environ.get("LOCALAPPDATA", "")
    candidates = [
        Path(pf86) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(pf) / "Microsoft" / "Edge" / "Application" / "msedge.exe",
        Path(pf) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(pf86) / "Google" / "Chrome" / "Application" / "chrome.exe",
        Path(local_app) / "Google" / "Chrome" / "Application" / "chrome.exe",
    ]
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _find_tapo_windows() -> list[int]:
    user32 = ctypes.windll.user32
    found: list[int] = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd: int, _lparam: int) -> bool:
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        if WINDOW_TITLE_MARKER in buf.value:
            cls_buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(hwnd, cls_buf, 64)
            if cls_buf.value.startswith("Chrome_WidgetWin"):
                found.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return found


def _set_taskbar_props(hwnd: int, ico_path: Path) -> None:
    """Set AppUserModelID and RelaunchIconResource on the HWND for Windows taskbar."""
    try:
        class GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", wintypes.DWORD),
                ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class PROPERTYKEY(ctypes.Structure):
            _fields_ = [("fmtid", GUID), ("pid", wintypes.DWORD)]

        class PROPVARIANT(ctypes.Structure):
            _fields_ = [
                ("vt", wintypes.USHORT),
                ("wReserved1", wintypes.USHORT),
                ("wReserved2", wintypes.USHORT),
                ("wReserved3", wintypes.USHORT),
                ("pwszVal", wintypes.LPWSTR),
                ("pad", ctypes.c_void_p),
            ]

        iid_ps = GUID(
            0x886D8EEB, 0x8CF2, 0x4446,
            (ctypes.c_ubyte * 8)(0x8D, 0x02, 0xCD, 0xBA, 0x1D, 0xBD, 0xCF, 0x99),
        )

        def pkey(pid: int) -> PROPERTYKEY:
            return PROPERTYKEY(
                GUID(
                    0x9F4C2855, 0x9F79, 0x4B39,
                    (ctypes.c_ubyte * 8)(0xA8, 0xD0, 0xE1, 0xD4, 0x2D, 0xE1, 0xD5, 0xF3),
                ),
                pid,
            )

        shell32 = ctypes.windll.shell32
        ole32 = ctypes.windll.ole32
        shell32.SHGetPropertyStoreForWindow.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long

        ole32.CoInitialize(None)
        ps_ptr = ctypes.c_void_p()
        hr = shell32.SHGetPropertyStoreForWindow(hwnd, ctypes.byref(iid_ps), ctypes.byref(ps_ptr))
        if hr != 0 or not ps_ptr.value:
            return

        vtable = ctypes.cast(
            ctypes.cast(ps_ptr, ctypes.POINTER(ctypes.c_void_p))[0],
            ctypes.POINTER(ctypes.c_void_p),
        )
        SetValue = ctypes.WINFUNCTYPE(
            ctypes.c_long, ctypes.c_void_p, ctypes.POINTER(PROPERTYKEY), ctypes.POINTER(PROPVARIANT)
        )(vtable[6])
        Commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtable[7])
        Release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])

        VT_LPWSTR = 31
        icon_res = f"{ico_path},0"
        relaunch_cmd = f'"{sys.executable}" "{BASE_DIR / "launch_app.pyw"}"'
        entries = [
            (5, "TapoVisorPC.App"),            # AppUserModel.ID
            (2, relaunch_cmd),                 # AppUserModel.RelaunchCommand
            (3, icon_res),                     # AppUserModel.RelaunchIconResource
            (4, "Tapo Visor PC"),              # AppUserModel.RelaunchDisplayNameResource
        ]
        for pid, value in entries:
            pk = pkey(pid)
            pv = PROPVARIANT()
            pv.vt = VT_LPWSTR
            pv.pwszVal = value
            SetValue(ps_ptr, ctypes.byref(pk), ctypes.byref(pv))
        Commit(ps_ptr)
        Release(ps_ptr)
    except Exception:
        pass


def _get_work_area() -> tuple[int, int, int, int]:
    user32 = ctypes.windll.user32
    rect = wintypes.RECT()
    SPI_GETWORKAREA = 0x0030
    if user32.SystemParametersInfoW(SPI_GETWORKAREA, 0, ctypes.byref(rect), 0):
        return rect.left, rect.top, rect.right, rect.bottom
    return 0, 0, user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)


def _apply_icon_handles(hwnd: int, ico_path: Path, hbig: int, hsm: int) -> None:
    user32 = ctypes.windll.user32
    WM_SETICON = 0x0080
    ICON_SMALL = 0
    ICON_BIG = 1
    GCLP_HICON = -14
    GCLP_HICONSM = -34
    _set_taskbar_props(hwnd, ico_path)
    if hbig:
        user32.SendMessageW(hwnd, WM_SETICON, ICON_BIG, hbig)
        user32.SetClassLongPtrW(hwnd, GCLP_HICON, hbig)
    if hsm:
        user32.SendMessageW(hwnd, WM_SETICON, ICON_SMALL, hsm)
        user32.SetClassLongPtrW(hwnd, GCLP_HICONSM, hsm)


def _acquire_watcher_mutex() -> int | None:
    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    handle = kernel32.CreateMutexW(None, True, MUTEX_NAME)
    ERROR_ALREADY_EXISTS = 183
    if not handle or kernel32.GetLastError() == ERROR_ALREADY_EXISTS:
        return None
    return handle


def watch_window(ico_path: Path, wait_seconds: float = 15.0) -> None:
    """Apply the custom CCTV icon and turn minimizing into a compact topmost PiP window."""
    if sys.platform != "win32":
        return

    user32 = ctypes.windll.user32
    IMAGE_ICON = 1
    LR_LOADFROMFILE = 0x0010
    SW_RESTORE = 9
    SW_MAXIMIZE = 3
    HWND_TOPMOST = -1
    HWND_NOTOPMOST = -2
    SWP_SHOWWINDOW = 0x0040
    SWP_NOACTIVATE = 0x0010

    user32.LoadImageW.restype = wintypes.HANDLE
    user32.LoadImageW.argtypes = [
        wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SetClassLongPtrW.restype = ctypes.c_void_p
    user32.SetClassLongPtrW.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_void_p]
    user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, ctypes.c_int, ctypes.c_int,
        ctypes.c_int, ctypes.c_int, wintypes.UINT,
    ]

    hbig = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 256, 256, LR_LOADFROMFILE) if ico_path.is_file() else 0
    hsm = user32.LoadImageW(None, str(ico_path), IMAGE_ICON, 32, 32, LR_LOADFROMFILE) if ico_path.is_file() else 0

    deadline = time.time() + wait_seconds
    hwnds: list[int] = []
    while time.time() < deadline:
        hwnds = _find_tapo_windows()
        if hwnds:
            break
        time.sleep(0.25)

    if not hwnds:
        return

    hwnd = hwnds[0]
    _apply_icon_handles(hwnd, ico_path, hbig, hsm)

    # Ensure only one background watcher manages this window
    mutex = _acquire_watcher_mutex()
    if mutex is None:
        return

    # Re-apply icon after page load completes in case Chromium refreshes it
    for delay in (1.5, 3.0):
        time.sleep(delay)
        if not user32.IsWindow(hwnd):
            return
        _apply_icon_handles(hwnd, ico_path, hbig, hsm)

    mini_mode = False
    allow_real_minimize = False
    saved_rect = (100, 80, 1280, 800)
    was_maximized = False
    last_rect = wintypes.RECT()

    try:
        while user32.IsWindow(hwnd):
            time.sleep(0.2)

            if user32.IsIconic(hwnd):
                if not mini_mode:
                    if allow_real_minimize:
                        continue
                    # First minimize: convert into compact always-on-top mini PiP window!
                    user32.ShowWindow(hwnd, SW_RESTORE)
                    _left, _top, right, bottom = _get_work_area()
                    x = max(0, right - MINI_WIDTH - MINI_MARGIN)
                    y = max(0, bottom - MINI_HEIGHT - MINI_MARGIN)
                    user32.SetWindowPos(
                        hwnd, HWND_TOPMOST, x, y, MINI_WIDTH, MINI_HEIGHT,
                        SWP_SHOWWINDOW | SWP_NOACTIVATE,
                    )
                    _apply_icon_handles(hwnd, ico_path, hbig, hsm)
                    mini_mode = True
                else:
                    # Second minimize while already in mini-PiP: let it stay truly minimized
                    user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | SWP_NOACTIVATE)
                    mini_mode = False
                    allow_real_minimize = True
                continue

            # Window is visible (not iconic)
            if allow_real_minimize:
                allow_real_minimize = False

            cur = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(cur)):
                continue
            cw = cur.right - cur.left
            ch = cur.bottom - cur.top

            if mini_mode:
                # If the user maximizes or drags it larger, exit mini-PiP and unpin from topmost
                if user32.IsZoomed(hwnd) or cw > 620 or ch > 440:
                    mini_mode = False
                    if user32.IsZoomed(hwnd):
                        user32.SetWindowPos(hwnd, HWND_NOTOPMOST, 0, 0, 0, 0, 0x0001 | 0x0002 | SWP_SHOWWINDOW)
                    else:
                        sx, sy, sw, sh = saved_rect
                        if was_maximized:
                            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, sx, sy, sw, sh, SWP_SHOWWINDOW)
                            user32.ShowWindow(hwnd, SW_MAXIMIZE)
                        else:
                            user32.SetWindowPos(hwnd, HWND_NOTOPMOST, cur.left, cur.top, cw, ch, SWP_SHOWWINDOW)
                    _apply_icon_handles(hwnd, ico_path, hbig, hsm)
            else:
                was_maximized = bool(user32.IsZoomed(hwnd))
                if not was_maximized and cw > 520 and ch > 360:
                    saved_rect = (cur.left, cur.top, cw, ch)
                last_rect = cur
    except Exception:
        pass
    finally:
        if mutex:
            ctypes.windll.kernel32.CloseHandle(mutex)


def main() -> None:
    if not is_port_open(HOST, PORT):
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen(
            [sys.executable, str(BASE_DIR / "server.py")],
            cwd=str(BASE_DIR),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creation_flags,
        )
        for _ in range(60):
            if is_port_open(HOST, PORT):
                break
            time.sleep(0.25)

    browser = find_app_browser()
    if browser:
        profile_dir = BASE_DIR / "app_profile"
        profile_dir.mkdir(parents=True, exist_ok=True)
        subprocess.Popen(
            [
                browser,
                f"--app={URL}",
                f"--user-data-dir={profile_dir}",
                "--no-first-run",
                "--no-default-browser-check",
                "--disable-features=msEdgeWelcomePage",
            ],
            cwd=str(BASE_DIR),
        )
        watch_window(ICON_PATH, wait_seconds=15.0)
    else:
        webbrowser.open(URL)


if __name__ == "__main__":
    main()
