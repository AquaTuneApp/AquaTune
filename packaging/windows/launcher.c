// SPDX-License-Identifier: GPL-3.0-only
// Run the private embedded interpreter in-process so the player stays our parent.
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

int wmain(int argc, wchar_t **argv) {
    wchar_t path[32768];
    const wchar_t dll[] = L"runtime\\python314.dll";
    DWORD count = GetModuleFileNameW(NULL, path, ARRAYSIZE(path));
    if (!count || count >= ARRAYSIZE(path) - ARRAYSIZE(dll)) return 1;
    wchar_t *base = wcsrchr(path, L'\\');
    if (!base) return 1;
    wcscpy(base + 1, dll);
    HMODULE python = LoadLibraryExW(path, NULL,
        LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!python) {
        fwprintf(stderr, L"Cannot load the AquaTune runtime (%lu). Reinstall AquaTune.\n", GetLastError());
        return 1;
    }
    typedef int (__cdecl *Entry)(int, wchar_t **);
    Entry run = (Entry)GetProcAddress(python, "Py_Main");
    if (!run) return 1;
    wchar_t **args = calloc((size_t)argc + 7, sizeof(wchar_t *));
    if (!args) return 1;
    args[0] = argv[0];
    args[1] = L"-I";
    args[2] = L"-X";
    args[3] = L"utf8";
    args[4] = L"-B";
    args[5] = L"-m";
    args[6] = L"aquatune";
    for (int i = 1; i < argc; ++i) args[i + 6] = argv[i];
    int status = run(argc + 6, args);
    free(args);
    return status;
}
