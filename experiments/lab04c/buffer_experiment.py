
import os
import signal
import sys

from pathlib import Path


mode = sys.argv[1]

if mode not in {"write", "flush", "fsync"}:
    raise ValueError("Invalid experiment mode")


directory = Path(__file__).with_name("data")
directory.mkdir(exist_ok=True)

path = directory / f"{mode}.txt"

# Explicitly use buffered file I/O.
file = open(path, "wb", buffering=8192)

file.write(b"Request-A\n")

if mode in {"flush", "fsync"}:
    file.flush()

if mode == "fsync":
    os.fsync(file.fileno())

print(
    f"Completed stage: {mode}",
    flush=True,
)

# Terminate without closing the file normally.
os.kill(os.getpid(), signal.SIGKILL)
