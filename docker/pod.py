"""Seed the model set on demand and supervise the browser service."""
import grp
import hashlib
import json
import os
from pathlib import Path
import signal
import shutil
import stat
import subprocess
import sys
import time

TOOLS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOLS / "tools"))
from comfy_health import health, import_failure
from model_metadata import metadata

COMFY = Path("/opt/wan/ComfyUI")
STATE = Path("/var/lib/wan")
VOLUME = Path("/mnt/wan-models")
WORKFLOW = TOOLS / "workflows/Wan22-I2V-Remix.json"
MANIFEST = (TOOLS / "docker/models.json").read_bytes()
MODELS = json.loads(MANIFEST)
SET_ID = hashlib.sha256(MANIFEST).hexdigest()
MODELSET = VOLUME / "modelsets" / SET_ID


START = time.monotonic()
stage = "boot"


def report(name, message):
    global stage
    stage = name
    print(f"[WAN +{time.monotonic()-START:.1f}s] [{name}] {message}", flush=True)


def start_ssh():
    keys = os.environ.pop("PUBLIC_KEY", "").strip()
    if not keys:
        report("SSH", "No RunPod PUBLIC_KEY supplied. Continuing without direct SSH")
        return None
    directory = Path("/run/wan-ssh")
    directory.mkdir(mode=0o700, exist_ok=True)
    Path("/run/sshd").mkdir(mode=0o755, exist_ok=True)
    authorized = directory / "authorized_keys"
    authorized.write_text(keys + "\n")
    authorized.chmod(0o600)
    subprocess.run(["ssh-keygen", "-l", "-f", str(authorized)], check=True,
                   stdout=subprocess.DEVNULL, timeout=5)
    host = directory / "host"
    if not host.exists():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(host)],
                       check=True, timeout=5)
    args = ["/usr/sbin/sshd", "-f", "/dev/null", "-h", str(host),
            "-o", "AuthorizedKeysFile=" + str(authorized), "-o", "UsePAM=yes",
            "-o", "PermitRootLogin prohibit-password", "-o", "AllowUsers root",
            "-o", "AuthenticationMethods publickey", "-o", "PasswordAuthentication no",
            "-o", "KbdInteractiveAuthentication no", "-o", "Subsystem sftp internal-sftp"]
    subprocess.run(args + ["-t"], check=True, timeout=5)
    daemon = subprocess.Popen(args + ["-D", "-e"], env={"PATH": os.environ["PATH"]})
    try:
        daemon.wait(timeout=0.3)
    except subprocess.TimeoutExpired:
        report("SSH", "Key-only root SSH started on TCP 22. Host fingerprint follows")
        subprocess.run(["ssh-keygen", "-lf", str(host) + ".pub"], timeout=5)
        return daemon
    raise RuntimeError(f"sshd exited with status {daemon.returncode}")


def require_mount():
    # Check the exact mount, rather than the filesystem containing the directory.
    if subprocess.run(["mountpoint", "-q", str(VOLUME)]).returncode:
        raise RuntimeError(f"Attach Wan-Models at {VOLUME} before seeding")
    if VOLUME.is_symlink():
        raise RuntimeError("Expected a dedicated mount at /mnt/wan-models")


def expected_file(path, model):
    info = path.lstat()
    return stat.S_ISREG(info.st_mode) and info.st_size == model["bytes"]


def verified_file(path, model):
    try:
        if not expected_file(path, model):
            return False
    except FileNotFoundError:
        return False
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest() == model["sha256"]


def check_models(root):
    marker = root / "complete.json"
    if not marker.is_file() or marker.stat().st_size != len(MANIFEST) or marker.read_bytes() != MANIFEST:
        raise RuntimeError(f"Missing or invalid completion manifest: {marker}")
    for model in MODELS:
        path = root / model["path"]
        if not expected_file(path, model):
            raise RuntimeError(f"Invalid published model file: {path}")


def seed():
    # Only one seed Pod may write to this dedicated prefix. The Global Volume
    # does not provide cross-Pod locking or atomic rename.
    MODELSET.mkdir(parents=True, exist_ok=True)
    complete = MODELSET / "complete.json"
    if complete.exists():
        check_models(MODELSET)
        print(f"Model set {SET_ID} is already published")
        return
    owner = MODELSET / "seeding.json"
    if owner.exists():
        if owner.read_bytes() != MANIFEST:
            raise RuntimeError("Unexpected seeding marker. Inspect the prefix before retrying.")
    else:
        if any(MODELSET.iterdir()):
            raise RuntimeError("Refusing to write into an unrecognized model-set directory")
        owner.write_bytes(MANIFEST)

    staging = STATE / "downloads" / SET_ID
    for index, model in enumerate(MODELS, 1):
        report("model", f"{index}/{len(MODELS)} checking {model['path']} ({model['bytes']} bytes)")
        destination = MODELSET / model["path"]
        if verified_file(destination, model):
            print(f"Already verified on volume: {model['path']}")
            continue

        local = staging / model["path"]
        if not verified_file(local, model):
            sha, size = metadata(model["url"])
            if (sha, size) != (model["sha256"], model["bytes"]):
                raise RuntimeError(f"Upstream metadata changed: {model['path']}")
            for attempt in range(3):
                report("download", f"{local.name} attempt {attempt+1}/3")
                result = subprocess.run(["bash", str(TOOLS / "docker/seed-file.sh"), model["url"], str(local)])
                if result.returncode == 0:
                    break
                if attempt == 2:
                    result.check_returncode()
                print(f"Retrying {model['path']} with the existing local partial")
                time.sleep(5)
        if not verified_file(local, model):
            raise RuntimeError(f"Staged model verification failed: {model['path']}")

        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_symlink() or (destination.exists() and not destination.is_file()):
            raise RuntimeError(f"Refusing to replace unexpected destination: {destination}")
        report("upload", f"Copying {local.name} to {VOLUME}")
        with local.open("rb") as source, destination.open("wb") as output:
            shutil.copyfileobj(source, output, length=8 * 1024 * 1024)
        report("SHA-256", f"Reading back {destination.name}")
        if not verified_file(destination, model):
            raise RuntimeError(f"Copied model verification failed: {model['path']}")
        print(f"Verified model on Global Volume: {model['path']}")

    complete.write_bytes(MANIFEST)
    check_models(MODELSET)
    print(f"Published model set {SET_ID}")


def local_paths(root):
    paths = STATE / "model-paths.yaml"
    paths.write_text("wan:\n  base_path: " + json.dumps(str(root)) + "\n"
                     + "".join(f"  {key}: {key}\n" for key in ("diffusion_models", "text_encoders", "vae", "loras")))
    rife = COMFY / "custom_nodes/ComfyUI-Frame-Interpolation/ckpts/rife/rife47.pth"
    rife.parent.mkdir(parents=True, exist_ok=True)
    target = root / "rife/rife47.pth"
    if rife.is_symlink():
        if rife.readlink() != target:
            raise RuntimeError("Unexpected local RIFE symlink")
    else:
        rife.symlink_to(target)
    return paths


def runtime_paths():
    for folder in ("input", "output", "temp", "user/default/workflows", "cache"):
        (STATE / folder).mkdir(parents=True, exist_ok=True)
    saved = STATE / "user/default/workflows" / WORKFLOW.name
    if not saved.exists():
        shutil.copyfile(WORKFLOW, saved)


def app_command(*extra):
    return [str(COMFY / "venv/bin/python"), "main.py", "--listen", "127.0.0.1", "--port", "8188",
            "--input-directory", str(STATE / "input"), "--output-directory", str(STATE / "output"),
            "--temp-directory", str(STATE / "temp"), "--user-directory", str(STATE / "user"), *extra]


def proxy_password():
    password = os.environ.pop("WAN_BROWSER_PASSWORD", "")
    if len(password) < 20 or any(ch in password for ch in "\r\n\x00"):
        raise RuntimeError("Set WAN_BROWSER_PASSWORD to a secret with at least 20 characters")
    STATE.mkdir(parents=True, exist_ok=True)
    proxy_group = grp.getgrnam("www-data").gr_gid
    os.chown(STATE, -1, proxy_group)
    STATE.chmod(0o750)
    password_file = STATE / "http-users"
    subprocess.run(["htpasswd", "-i", "-B", "-c", str(password_file), "wan"],
                   input=password + "\n", text=True, check=True, stdout=subprocess.DEVNULL)
    os.chown(password_file, -1, proxy_group)
    password_file.chmod(0o640)


def verify_gpu_stack():
    python = str(COMFY / "venv/bin/python")
    subprocess.run([python, "-m", "pip", "check"], check=True)
    subprocess.run([python, str(TOOLS / "tools/protect_stack.py"), "check",
                    str(COMFY / "wan-cloud-constraints.txt")], check=True)
    subprocess.run([python, str(TOOLS / "tools/check_diffusers.py")], check=True)
    subprocess.run([python, "-c", "import torch, cupy; "
                    "assert torch.cuda.is_available(); "
                    "assert cupy.arange(3).sum().item() == 3"], check=True)


def serve(mode):
    os.umask(0o077)
    report("auth", "Configuring browser authentication")
    proxy_password()
    runtime_paths()
    ready = STATE / "ready"
    ready.unlink(missing_ok=True)
    processes = []

    def spawn(args, **kwargs):
        process = subprocess.Popen(args, start_new_session=True, **kwargs)
        processes.append(process)
        return process

    log_path = STATE / "comfy.log"
    try:
        proxy = spawn(["nginx", "-c", str(TOOLS / "docker/nginx.conf"), "-g", "daemon off;"])
        report("storage", "Checking Wan-Models at /mnt/wan-models")
        require_mount()
        if mode == "seed":
            report("seed", "Checking published model set")
            seed()
        check_models(MODELSET)
        paths = local_paths(MODELSET)
        report("GPU", "Checking NVIDIA driver and GPU compatibility")
        gpu = subprocess.check_output(["nvidia-smi", "--query-gpu=name,compute_cap,memory.total",
                                       "--format=csv,noheader,nounits"], text=True)
        if not gpu.strip() or any(float(line.split(",")[1]) >= 10 for line in gpu.splitlines()):
            raise RuntimeError("The pinned CUDA wheels require a supported pre-Blackwell GPU")
        print(gpu.rstrip())

        extra = ["--extra-model-paths-config", str(paths)]
        if mode == "validate":
            verify_gpu_stack()
            extra.append("--cache-none")
        with log_path.open("wb") as output, log_path.open(errors="replace") as log:
            report("ComfyUI", "Starting ComfyUI and checking workflow nodes (300s timeout)")
            app = spawn(app_command(*extra), cwd=COMFY, stdout=output, stderr=subprocess.STDOUT)
            deadline = time.monotonic() + 300
            last = "ComfyUI is initializing"
            while True:
                for line in log:
                    print(line, end="")
                    if problem := import_failure(line):
                        raise RuntimeError(problem)
                if (code := app.poll()) is not None:
                    print(log.read(), end="")
                    raise RuntimeError(f"ComfyUI exited with status {code}")
                if (code := proxy.poll()) is not None:
                    raise RuntimeError(f"Browser proxy exited with status {code}")
                if not ready.exists():
                    try:
                        health(8188, WORKFLOW)
                    except (OSError, ValueError, RuntimeError) as error:
                        last = str(error)
                    else:
                        ready.touch()
                        report("READY", "COMFYUI READY | workflow nodes verified | authenticated HTTP 8888")
                    if not ready.exists() and time.monotonic() >= deadline:
                        raise RuntimeError(f"ComfyUI readiness timed out: {last}")
                time.sleep(1)
    finally:
        ready.unlink(missing_ok=True)
        for process in reversed(processes):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait()


def stop(_signal, _frame):
    raise SystemExit(0)


def main():
    os.dup2(1, 2)
    signal.signal(signal.SIGTERM, stop)
    try:
        ssh = start_ssh()
    except Exception as error:
        report("SSH WARNING", f"{error}. Check RunPod public keys. Continuing without SSH")
        ssh = None
    try:
        mode = os.environ.get("WAN_MODE", "serve")
        if mode not in {"serve", "seed", "validate"}:
            raise RuntimeError("WAN_MODE must be serve, seed or validate")
        serve(mode)
    except Exception as error:
        report("FAILED", f"{stage} failed ({type(error).__name__}) {error}. "
               "Check preceding logs, disk space and /var/lib/wan/comfy.log if present")
        if ssh and ssh.poll() is None:
            report("RECOVERY", "Application offline. SSH remains available. Pod still bills until stopped")
            ssh.wait()
        return 1
    finally:
        if ssh and ssh.poll() is None:
            ssh.terminate()
            ssh.wait(timeout=5)


if __name__ == "__main__":
    sys.exit(main())
