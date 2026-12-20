"""Exercise the seed/resume contract without a Pod or large downloads."""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("wan_pod", ROOT / "docker/pod.py")
pod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pod)


class VolumeSeedTest(unittest.TestCase):
    def test_interrupted_upload_reuses_completed_file_and_publishes_after_verification(self):
        files = {"diffusion_models/high": b"high-model", "rife/rife47.pth": b"rife-model"}
        models = [
            {"path": path, "url": "https://example.invalid/" + Path(path).name,
             "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
            for path, data in files.items()
        ]
        manifest = json.dumps(models).encode()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "global" / "modelset"
            state = Path(tmp) / "local"
            completed = root / models[0]["path"]
            partial = root / models[1]["path"]
            completed.parent.mkdir(parents=True)
            partial.parent.mkdir(parents=True)
            completed.write_bytes(files[models[0]["path"]])
            partial.write_bytes(b"incomplete")
            (root / "seeding.json").write_bytes(manifest)

            def download(command):
                destination = Path(command[-1])
                self.assertEqual(command[-2], models[1]["url"])
                self.assertFalse((root / "complete.json").exists())
                destination.parent.mkdir(parents=True)
                destination.write_bytes(files[models[1]["path"]])
                return SimpleNamespace(returncode=0)

            with (mock.patch.multiple(pod, MODELSET=root, STATE=state, MODELS=models, MANIFEST=manifest),
                  mock.patch.object(pod, "metadata", return_value=(models[1]["sha256"], models[1]["bytes"])),
                  mock.patch.object(pod.subprocess, "run", side_effect=download) as downloader):
                pod.seed()
                self.assertEqual(partial.read_bytes(), files[models[1]["path"]])
                self.assertEqual((root / "complete.json").read_bytes(), manifest)
                with mock.patch.object(pod, "verified_file", side_effect=AssertionError("weights were hashed")):
                    pod.seed()
                    pod.check_models(root)
                    partial.write_bytes(b"truncated")
                    with self.assertRaisesRegex(RuntimeError, "Invalid published model"):
                        pod.check_models(root)
                downloader.assert_called_once()

    def test_unrecognized_prefix_is_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            foreign = root / "existing"
            foreign.write_bytes(b"preserve")
            with mock.patch.object(pod, "MODELSET", root):
                with self.assertRaisesRegex(RuntimeError, "unrecognized"):
                    pod.seed()
            self.assertEqual(foreign.read_bytes(), b"preserve")


if __name__ == "__main__":
    unittest.main()
