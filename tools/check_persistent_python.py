"""Validate the active Python's persistent base, standard library and headers."""
import argparse
from pathlib import Path
import sys
import sysconfig


def check(root, *, require_venv=False, headers=False):
    root = Path(root).resolve()

    def inside(path, description):
        if not path or not Path(path).resolve().is_relative_to(root):
            raise RuntimeError(f"{description} is outside persistent Python directory {root}: {path}")

    if sys.version_info[:2] != (3, 11):
        raise RuntimeError("Persistent Python 3.11 is required")
    inside(sys.base_prefix, "Python base")
    inside(sysconfig.get_path("stdlib"), "Python standard library")
    if require_venv:
        if sys.prefix == sys.base_prefix:
            raise RuntimeError("ComfyUI Python is not a virtual environment")
        cfg = Path(sys.prefix) / "pyvenv.cfg"
        if not cfg.is_file() or not any(
            line.strip().lower() == "include-system-site-packages = false"
            for line in cfg.read_text().splitlines()
        ):
            raise RuntimeError(f"System site packages must be disabled in {cfg}")
    if headers:
        for name, path in (("Python.h", sysconfig.get_path("include")),
                           ("pyconfig.h", sysconfig.get_config_var("CONFINCLUDEPY"))):
            inside(path, f"{name} directory")
            header = Path(path) / name
            if not header.is_file() or header.stat().st_size == 0:
                raise RuntimeError(f"Missing persistent Python header: {header}")
            inside(header, name)
    print(f"Persistent Python base: {sys.base_prefix}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("--venv", action="store_true")
    parser.add_argument("--headers", action="store_true")
    args = parser.parse_args()
    try:
        check(args.root, require_venv=args.venv, headers=args.headers)
    except (OSError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
