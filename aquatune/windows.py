# SPDX-License-Identifier: GPL-3.0-only
"""Windows user PATH integration and process queries for the desktop adapter."""

import csv
import ctypes
import ntpath
import os
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path


def running(name):
    tool = Path(os.environ["SystemRoot"]) / "System32" / "tasklist.exe"
    try:
        result = subprocess.run(
            [tool, "/FO", "CSV", "/NH", "/FI", f"IMAGENAME eq {name}"],
            capture_output=True,
            timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
    except subprocess.TimeoutExpired as exc:
        raise OSError(f"Could not check whether {name} is running") from exc
    if result.returncode:
        raise OSError(f"Could not check whether {name} is running")
    rows = csv.reader(result.stdout.decode("ascii", "replace").splitlines())
    return any(row and row[0].casefold() == name.casefold() for row in rows)


def user_path(value, folder, install):
    def normalized(part):
        return ntpath.normcase(ntpath.normpath(ntpath.expandvars(part.strip().strip('"'))))

    target = normalized(folder)
    parts = value.split(";") if value else []
    found = any(normalized(part) == target for part in parts)
    if install:
        if found:
            return value
        return value + (";" if value and not value.endswith(";") else "") + folder
    return ";".join(part for part in parts if normalized(part) != target)


def integrate(install):
    import winreg

    folder = str(Path(sys.executable).parent)
    flags = winreg.KEY_READ | winreg.KEY_WRITE
    with (
        winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, flags) as env,
        winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\AquaTune", 0, flags) as state,
    ):
        try:
            value, kind = winreg.QueryValueEx(env, "Path")
        except FileNotFoundError:
            value, kind = "", winreg.REG_EXPAND_SZ
        if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            raise ValueError("Unsupported registry type for the user PATH")
        if not install:
            try:
                folder = winreg.QueryValueEx(state, "AddedPath")[0]
            except FileNotFoundError:
                return
        updated = user_path(value, folder, install)
        if updated != value:
            if len(updated) >= 32767:
                raise ValueError("The user PATH is too long")
            winreg.SetValueEx(env, "Path", 0, kind, updated)
            if install:
                winreg.SetValueEx(state, "AddedPath", 0, winreg.REG_SZ, folder)
        if not install:
            winreg.DeleteValue(state, "AddedPath")
    # Notify Explorer so new terminals can find the CLI.
    ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x001A, 0, "Environment", 2, 3000, None)


def image(pid):
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    handle = kernel.OpenProcess(0x101000, False, pid)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION
    if not handle:
        return None
    try:
        if kernel.WaitForSingleObject(handle, 0) != 258:
            return None
        buf = ctypes.create_unicode_buffer(32768)
        count = wintypes.DWORD(len(buf))
        if kernel.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(count)):
            return Path(buf.value)
        return None
    finally:
        kernel.CloseHandle(handle)
