"""The few things only Windows itself can do: one copy at a time, and no programs left behind."""

import ctypes
import os
import subprocess
import threading
import winreg
from ctypes import wintypes

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateMutexW.restype = k32.CreateEventW.restype = k32.OpenEventW.restype = k32.OpenProcess.restype = k32.CreateJobObjectW.restype = wintypes.HANDLE
k32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]
k32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
k32.WaitForMultipleObjects.argtypes = [wintypes.DWORD, ctypes.POINTER(wintypes.HANDLE), wintypes.BOOL, wintypes.DWORD]
k32.SetEvent.argtypes = [wintypes.HANDLE]
_kept, _job = [], []  # handles that have to stay open for as long as we run


def only_copy(name: str) -> bool:
    """Whether this is the first one. The installer looks for the same name to see if the app is open."""
    _kept.append(k32.CreateMutexW(None, False, name))
    return ctypes.get_last_error() != 183


class _Limits(ctypes.Structure):
    _fields_ = [("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("sizes", ctypes.c_size_t * 2), ("count", wintypes.DWORD), ("affinity", ctypes.c_size_t), ("classes", wintypes.DWORD * 2),
                ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]


def ends_with_us(process: subprocess.Popen) -> None:
    """It and whatever it starts end when this program does, even if this one crashes."""
    if not _job:
        job, limits = k32.CreateJobObjectW(None, None), _Limits()
        limits.flags = 0x2000  # end them all when the job is closed
        k32.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
        _job.append(job)
    k32.AssignProcessToJobObject(_job[0], int(process._handle))


class Bell:
    """How the window tells the radio, which has no window or keyboard, to stop."""

    def __init__(self):
        self.name = f"feedbackfm-{os.getpid()}-{os.urandom(4).hex()}"
        self._event = k32.CreateEventW(None, True, False, self.name)

    def ring(self) -> None:
        k32.SetEvent(self._event)


def when_told(name: str, parent: int, stop: threading.Event) -> None:
    """Set `stop` when the bell rings, or when the window's program is gone."""
    handles = [h for h in (k32.OpenEventW(0x100000, False, name), k32.OpenProcess(0x100000, False, parent)) if h]

    def wait():
        if handles:
            k32.WaitForMultipleObjects(len(handles), (wintypes.HANDLE * len(handles))(*handles), False, 0xFFFFFFFF)
        stop.set()
    threading.Thread(target=wait, daemon=True).start()


def answer_links(program: str) -> None:
    """Open feedbackfm: links with this app, if none does. The installer sees to it, but the other version may have been removed since."""
    key = r"Software\Classes\feedbackfm"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key + r"\shell\open\command") as k:
            if os.path.exists(winreg.QueryValueEx(k, "")[0].split('"')[1]):
                return
    except (OSError, IndexError):
        pass
    try:
        for name, value in (("", "URL:Feedback FM"), (r"\DefaultIcon", f"{program},0"), (r"\shell\open\command", f'"{program}" "%1"')):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key + name) as k:
                winreg.SetValueEx(k, "", 0, winreg.REG_SZ, value)
                if not name:
                    winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
    except OSError as e:
        print(f"Couldn't sign up for links: {e}")


def let_come_forward() -> None:
    """Windows only lets a program take the foreground if the one in front allows it."""
    ctypes.windll.user32.AllowSetForegroundWindow(-1)


def graphics_card() -> tuple[str, int] | None:
    """The biggest NVIDIA card: its name and memory in MB."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=15, creationflags=subprocess.CREATE_NO_WINDOW)
        cards = [(name.strip(), int(mb)) for name, mb in (line.rsplit(",", 1) for line in out.stdout.strip().splitlines())]
        return max(cards, key=lambda c: c[1], default=None)
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
