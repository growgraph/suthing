"""Import every module of each package in the ``compat`` dependency group.

Those releases pin suthing with no upper bound, so every fresh install of them
takes the newest suthing; a removed name or dependency breaks them on import.
"""

import importlib
import pkgutil
import sys
import traceback

PACKAGES = sys.argv[1:]

failures: list[str] = []
count = 0
for name in PACKAGES:
    root = importlib.import_module(name)
    for info in pkgutil.walk_packages(root.__path__, prefix=f"{name}."):
        count += 1
        try:
            importlib.import_module(info.name)
        except Exception:  # noqa: BLE001 -- any error on import is a failure to report
            failures.append(f"{info.name}\n{traceback.format_exc()}")

for failure in failures:
    print(failure, file=sys.stderr)
print(f"imported {count - len(failures)} of {count} modules")
sys.exit(1 if failures else 0)
