"""Exercise the actual entrypoint on isolated loopback without a GPU or volume."""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import time

command = [sys.executable, str(Path(__file__).with_name("pod.py"))]
env = dict(os.environ, WAN_BROWSER_PASSWORD=secrets.token_hex(20), WAN_MODE="seed")
env.pop("PUBLIC_KEY", None)
result = subprocess.run(command, env=env, stdout=subprocess.PIPE, timeout=15)
assert result.returncode == 1 and b"[FAILED] storage" in result.stdout, result.stdout
with tempfile.TemporaryDirectory() as tmp:
    key = Path(tmp) / "client"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
    env["PUBLIC_KEY"] = key.with_suffix(".pub").read_text()
    log = Path(tmp) / "boot"
    with log.open("wb") as output:
        process = subprocess.Popen(command, env=env, stdout=output)
        try:
            for _ in range(100):
                if b"[RECOVERY]" in log.read_bytes() or process.poll() is not None:
                    break
                time.sleep(.1)
            data = log.read_text()
            print(data)
            assert data.index("[SSH]") < data.index("[FAILED] storage") < data.index("[RECOVERY]")
            known = Path(tmp) / "known"
            known.write_text("127.0.0.1 " + Path("/run/wan-ssh/host.pub").read_text())
            login = ["ssh", "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known}",
                     "-o", "BatchMode=yes", "-i", key, "root@127.0.0.1", "id -u"]
            assert subprocess.check_output(login, timeout=10).strip() == b"0"
            denied = subprocess.run(["ssh", "-v", "-o", "PubkeyAuthentication=no", *login[1:]],
                                    stderr=subprocess.PIPE, timeout=10)
            assert denied.returncode == 255 and b"Permission denied (publickey)" in denied.stderr
        finally:
            process.terminate()
            process.wait(timeout=10)
print("Optional SSH, key-only login and recovery after missing mount passed")
