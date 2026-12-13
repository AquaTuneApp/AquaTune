# SPDX-License-Identifier: GPL-3.0-only
"""Windows user PATH integration and process queries for the desktop adapter."""

import csv
import ctypes
import ntpath
import os
import shutil
import subprocess
import sys
from ctypes import wintypes
from pathlib import Path
from zipfile import ZipFile, is_zipfile

from .core import Error, digest, encode, read_json, write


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
    for name, expected in files.items():
        path = folder / name
        if not path.is_relative_to(folder) or ".." in path.parts:
            raise Error("Invalid installation record")
        check_path(path)
        if path.exists() and (not path.is_file() or digest(path.read_bytes()) != expected):
            raise Error(f"File changed outside AquaTune: {path}")


def deploy(source, folder, menu, registered):
    check_path(folder / RECEIPT)
    check_path(menu)
    record = read_json(folder / RECEIPT, {})
    archive = folder / "aquatune.pyz"
    legacy = False
    if registered and not record and is_zipfile(archive) and (folder / "Uninstall.exe").is_file():
        with ZipFile(archive) as current:
            legacy = {"aquatune/__main__.py", "aquatune/clients.py", "aquatune/__init__.py"} <= set(
                current.namelist()
            )
    if folder.exists() and any(folder.iterdir()) and not (registered and (legacy or record)):
        raise Error(f"Unmanaged installation at {folder}")
    owned = record.get("files", {})
    links = record.get("links", {})
    check_files(folder, owned)
    check_files(menu, links)
    names = [p.relative_to(source) for p in source.rglob("*") if p.is_file()]
    for name in [*names, Path("Uninstall.exe")]:
        path = folder / name
        check_path(path)
        if path.exists() and (
            not path.is_file() or path.stat().st_nlink != 1 or not (legacy or str(name) in owned)
        ):
            raise Error(f"Unmanaged file at {path}")
    for name in LINKS:
        path = menu / name
        check_path(path)
        if path.exists() and (not registered or not path.is_file()):
            raise Error(f"Unmanaged shortcut at {path}")
        if not path.exists():
            links[name] = None
    for name in names:
        dest = folder / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, dest)
    write(
        folder / RECEIPT,
        encode({"files": {str(n): digest((source / n).read_bytes()) for n in names}, "links": links}),
    )


def integrate(install, menu):
    import winreg

    root = Path(sys.executable).parent
    folder = str(root)
    receipt = root / RECEIPT
    check_path(receipt)
    record = read_json(receipt)
    if install:
        record["files"]["Uninstall.exe"] = digest((root / "Uninstall.exe").read_bytes())
        record["links"] = {name: digest((menu / name).read_bytes()) for name in record["links"]}
        write(receipt, encode(record))
    else:
        check_files(root, record["files"])
        check_files(menu, record["links"])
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
                if Path(winreg.QueryValueEx(state, "AddedPath")[0]) != root:
                    folder = None
            except FileNotFoundError:
                folder = None
        updated = user_path(value, folder, install) if folder else value
        if updated != value:
            if len(updated) >= 32767:
                raise ValueError("The user PATH is too long")
            winreg.SetValueEx(env, "Path", 0, kind, updated)
            if install:
                winreg.SetValueEx(state, "AddedPath", 0, winreg.REG_SZ, folder)
        if not install and folder:
            winreg.DeleteValue(state, "AddedPath")
    if not install:
        for name in LINKS:
            if name in record["links"]:
                (menu / name).unlink(missing_ok=True)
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
