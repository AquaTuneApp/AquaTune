# SPDX-License-Identifier: GPL-3.0-only
"""Windows user PATH integration and process queries for the desktop adapter."""

import csv
import ctypes
import ntpath
import os
import subprocess
from contextlib import ExitStack, suppress
from ctypes import wintypes
from pathlib import Path

from . import __version__
from .core import CheckedChange, Error, digest, encode, fingerprint, read_json, replace_files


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


RECEIPT = ".aquatune-files.json"
LINKS = ("Spotifast.lnk", "AquaTune CLI.lnk")


def check_path(path):
    for part in (path, *path.parents):
        if part.is_symlink() or (
            part.exists() and getattr(part.lstat(), "st_file_attributes", 0) & 0x400
        ):
            raise Error(f"Refusing to modify a redirected path: {part}")
        if part != path and part.exists() and not part.is_dir():
            raise Error(f"Expected a directory at {part}")


def check_files(folder, files):
    checked = {}
    for name, expected in files.items():
        path = folder / name
        if not path.is_relative_to(folder) or ".." in path.parts or Path(name).anchor:
            raise Error("Invalid installation record")
        check_path(path)
        present = path.exists()
        checked[path] = expected if present else None
        if present and (
            not path.is_file() or path.stat().st_nlink != 1 or digest(path.read_bytes()) != expected
        ):
            raise Error(f"File changed outside AquaTune: {path}")
    return checked


def inventory(folder, menu, registered):
    check_path(folder / RECEIPT)
    check_path(menu)
    if not registered:
        if folder.exists() and any(folder.iterdir()):
            raise Error(f"Unmanaged installation at {folder}")
        return {}, {}, {}
    checked = {folder / RECEIPT: fingerprint(folder / RECEIPT)}
    record = read_json(folder / RECEIPT, {})
    files, links = record.get("files"), record.get("links")
    if not isinstance(files, dict) or not files or not isinstance(links, dict) or links.keys() - LINKS:
        raise Error(f"Missing or invalid AquaTune installation record at {folder}")
    checked.update(check_files(folder, files))
    checked.update(check_files(menu, links))
    return files, links, checked


def deploy(source, folder, menu, registered):
    owned, links, checked = inventory(folder, menu, registered)
    files = {str(p.relative_to(source)): p for p in source.rglob("*") if p.is_file()}
    shortcuts = {name: source.parent / "Shortcuts" / name for name in LINKS}
    changes = {}
    for root, previous, payload in ((folder, owned, files), (menu, links, shortcuts)):
        for name, src in payload.items():
            path = root / name
            check_path(path)
            if path.exists() and name not in previous:
                raise Error(f"Unmanaged file at {path}")
            changes[path] = src.read_bytes()
    changes[folder / RECEIPT] = encode(
        {
            "files": {name: digest(changes[folder / name]) for name in files},
            "links": {name: digest(changes[menu / name]) for name in shortcuts},
        }
    )
    changes = {p: CheckedChange(data, checked.get(p)) for p, data in changes.items()}
    with replace_files(changes):
        integrate(folder, True)


def remove(folder, menu):
    files, links, checked = inventory(folder, menu, True)
    paths = [folder / name for name in files] + [menu / name for name in links] + [folder / RECEIPT]
    for path in paths:
        if path.exists():
            with path.open("r+b"):
                pass
    with replace_files({p: CheckedChange(None, checked[p]) for p in paths}):
        integrate(folder, False)
    directories = {p for path in paths for p in path.parents if p.is_relative_to(folder)}
    for directory in sorted(directories, reverse=True):
        with suppress(OSError):
            directory.rmdir()


def integrate(root, install):
    import winreg

    flags = winreg.KEY_READ | winreg.KEY_WRITE
    registration = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\AquaTune"
    with (
        winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, "Environment", 0, flags) as env,
        winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, r"Software\AquaTune", 0, flags) as state,
        winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, registration, 0, flags) as app,
        ExitStack() as rollback,
    ):

        def change(key, name, value, kind=winreg.REG_SZ):
            try:
                old, original_kind = winreg.QueryValueEx(key, name)
            except FileNotFoundError:
                if value is None:
                    return
                rollback.callback(winreg.DeleteValue, key, name)
            else:
                rollback.callback(winreg.SetValueEx, key, name, 0, original_kind, old)
            if value is None:
                winreg.DeleteValue(key, name)
            else:
                winreg.SetValueEx(key, name, 0, kind, value)

        try:
            value, kind = winreg.QueryValueEx(env, "Path")
        except FileNotFoundError:
            value, kind = "", winreg.REG_EXPAND_SZ
        if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
            raise ValueError("Unsupported registry type for the user PATH")
        try:
            added = Path(winreg.QueryValueEx(state, "AddedPath")[0])
        except FileNotFoundError:
            added = None
        cli = root / "bin"
        updated = value
        if added == root or (added == cli and not install):
            updated = user_path(updated, str(added), False)
            change(state, "AddedPath", None)
        if install:
            new = user_path(updated, str(cli), True)
            if new != updated:
                change(state, "AddedPath", str(cli))
            updated = new
        if updated != value:
            if len(updated) >= 32767:
                raise ValueError("The user PATH is too long")
            change(env, "Path", updated, kind)
        fields = {
            "DisplayName": "AquaTune",
            "Publisher": "AquaTuneApp",
            "DisplayVersion": __version__,
            "DisplayIcon": str(root / "aquatune.exe"),
            "InstallLocation": str(root),
            "UninstallString": f'"{root / "Uninstall.exe"}"',
            "NoModify": 1,
            "NoRepair": 1,
        }
        for name, data in fields.items():
            change(
                app, name, data if install else None, winreg.REG_DWORD if data == 1 else winreg.REG_SZ
            )
        rollback.pop_all()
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


def private_path(path):
    security = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    token = wintypes.HANDLE()
    if not security.OpenProcessToken(wintypes.HANDLE(-1), 8, ctypes.byref(token)):
        return False
    try:
        size = wintypes.DWORD()
        security.GetTokenInformation(token, 1, None, 0, ctypes.byref(size))
        user = ctypes.create_string_buffer(size.value)
        if not security.GetTokenInformation(token, 1, user, size, ctypes.byref(size)):
            return False
        sid = ctypes.c_void_p.from_buffer(user)
    finally:
        kernel.CloseHandle(token)
    owner, acl, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    if security.GetNamedSecurityInfoW(
        str(path), 1, 5, ctypes.byref(owner), None, ctypes.byref(acl), None, ctypes.byref(descriptor)
    ):
        return False
    try:
        if not acl or not owner or not security.EqualSid(owner, sid):
            return False
        count = ctypes.c_ushort.from_address(acl.value + 4).value
        for index in range(count):
            entry = ctypes.c_void_p()
            if not security.GetAce(acl, index, ctypes.byref(entry)):
                return False
            kind = ctypes.c_ubyte.from_address(entry.value).value
            if kind == 1:
                continue
            if kind != 0:
                return False
            trustee = ctypes.c_void_p(entry.value + 8)
            if not security.EqualSid(sid, trustee) and not any(
                security.IsWellKnownSid(trustee, value) for value in (3, 22, 26)
            ):
                return False
        return True
    finally:
        kernel.LocalFree(descriptor)
