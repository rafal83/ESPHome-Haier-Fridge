"""Syntax-check the opt-in TX branch without making an armed firmware image.

Run after an ordinary passive ESPHome build, on any host with that IDF toolchain.
Only compiler parsing is requested; no link, upload, UART, network or RX/TX I/O.
"""
import argparse
import json
from pathlib import Path
import shlex
import subprocess
import os

parser = argparse.ArgumentParser()
parser.add_argument("compile_commands", type=Path)
args = parser.parse_args()
commands = json.loads(args.compile_commands.read_text(encoding="utf-8"))
entry = next(c for c in commands if c["file"].replace("\\", "/").endswith("haier_diag/haier_diag.cpp"))
argv = entry.get("arguments")
if argv is None and os.name == "nt":
    # CMake uses Windows command-line quoting, including backslashes in the
    # compiler path. POSIX shlex would silently remove those backslashes.
    import ctypes
    split = ctypes.windll.shell32.CommandLineToArgvW
    split.argtypes = [ctypes.c_wchar_p, ctypes.POINTER(ctypes.c_int)]
    split.restype = ctypes.POINTER(ctypes.c_wchar_p)
    argc = ctypes.c_int()
    pointer = split(entry["command"], ctypes.byref(argc))
    if not pointer:
        raise OSError("Cannot parse CMake compiler command")
    argv = [pointer[i] for i in range(argc.value)]
    ctypes.windll.kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    ctypes.windll.kernel32.LocalFree(pointer)
elif argv is None:
    argv = shlex.split(entry["command"])
filtered, skip = [], False
for item in argv:
    if skip:
        skip = False
        continue
    if item in ("-o", "-MF", "-MT"):
        skip = True
        continue
    if item in ("-c", "-MD", "-MMD", "-MP"):
        continue
    filtered.append(item)
filtered += ["-DHAIER_DIAG_EXPERIMENTAL_TX", "-fsyntax-only"]
subprocess.run(filtered, cwd=entry["directory"], check=True)
print("Experimental TX branch syntax check passed; no firmware linked or uploaded")
