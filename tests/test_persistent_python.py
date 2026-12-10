"""Persistence checks with isolated Python-layout fixtures, without downloads."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("persistent", ROOT / "tools/check_persistent_python.py")
persistent = importlib.util.module_from_spec(spec)
spec.loader.exec_module(persistent)


class PersistentPython(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root / "python" / "cpython"
        self.include = self.base / "include"
        self.include.mkdir(parents=True)
        for name in ("Python.h", "pyconfig.h"):
            (self.include / name).write_text("fixture")
        self.venv = self.root / "venv"
        self.venv.mkdir()
        (self.venv / "pyvenv.cfg").write_text("include-system-site-packages = false\n")
        for p in (patch.object(persistent.sys, "version_info", (3, 11, 9)),
                  patch.object(persistent.sys, "base_prefix", str(self.base)),
                  patch.object(persistent.sys, "prefix", str(self.venv)),
                  patch.object(persistent.sysconfig, "get_path", side_effect=lambda name: str(self.include if name == "include" else self.base / "lib")),
                  patch.object(persistent.sysconfig, "get_config_var", return_value=str(self.include))):
            p.start()
            self.addCleanup(p.stop)

    def check(self):
        persistent.check(self.root / "python", require_venv=True, headers=True)

    def test_valid_venv_and_headers(self):
        self.check()

    def test_temporary_system_interpreter_rejected(self):
        with patch.object(persistent.sys, "base_prefix", "/usr"):
            with self.assertRaisesRegex(RuntimeError, "Python base"):
                self.check()

    def test_temporary_standard_library_rejected(self):
        with patch.object(persistent.sysconfig, "get_path", side_effect=lambda name: "/usr/lib" if name == "stdlib" else str(self.include)):
            with self.assertRaisesRegex(RuntimeError, "standard library"):
                self.check()

    def test_symlinked_header_outside_volume_rejected(self):
        outside = self.root / "outside.h"
        outside.write_text("header")
        (self.include / "Python.h").unlink()
        (self.include / "Python.h").symlink_to(outside)
        with self.assertRaisesRegex(RuntimeError, "Python.h"):
            self.check()

    def test_missing_header_rejected(self):
        (self.include / "pyconfig.h").unlink()
        with self.assertRaisesRegex(RuntimeError, "pyconfig.h"):
            self.check()

    def test_system_site_packages_rejected(self):
        (self.venv / "pyvenv.cfg").write_text("include-system-site-packages = true\n")
        with self.assertRaisesRegex(RuntimeError, "System site packages"):
            self.check()

    def test_base_interpreter_rejected_as_venv(self):
        with patch.object(persistent.sys, "prefix", str(self.base)):
            with self.assertRaisesRegex(RuntimeError, "not a virtual environment"):
                self.check()
