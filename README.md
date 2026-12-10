# WAN Cloud Toolkit

Installer and launcher for a pinned ComfyUI/Wan video workflow on a **RunPod NVIDIA GPU pod**. These scripts run inside the rented pod, with persistent storage mounted at `/workspace`.

## A6000 memory investigation

For the existing **48GB VRAM / 50GB RAM** machine, see the
[controlled memory test and queue-idle cleanup procedure](docs/a6000-memory.md).
Separate 12- and 8-block experimental workflows are prepared; the canonical
workflow and GUI are unchanged. The existing recorder now captures idle/process
and container memory as well as per-generation metrics. These experiments and
native cleanup are **not GPU-validated**; no pod launch or generation is automatic.

## Persistent installation and startup

The previous EU-SE-1 volume was deleted. A fresh network volume and first-time installation are required. After the operator chooses a compatible pod and volume, the toolkit operator must verify the actual mount identity and capacity, inspect the template and GPU, then run `./bootstrap.sh --with-models` in a logged tmux session only when authorized. The scripts never create cloud resources.

Python 3.11 from Astral uv's Python Build Standalone is stored in `/workspace/wan-python`; uv is in `/workspace/wan-tools`. ComfyUI, its venv, models and outputs live under `/workspace/ComfyUI`; caches use `/workspace/wan-cache`, and logs use `/workspace/wan-cloud-logs`. Keep the toolkit checkout and workflows on the volume too. The venv must retain the same absolute paths. Native libraries (including glibc), NVIDIA driver, `cc`, `c++`, `make`, `ldd`, `ffmpeg`, and CUDA runtime/compiler libraries for CuPy remain requirements of a compatible template; persistent Python does not make the OS portable. Installation verifies interpreter headers; actual compiled nodes and GPU execution still require testing on the chosen template.

For later starts, verify the volume identity, capacity, GPU and existing processes, then run `./start.sh` in named tmux. Startup checks the mount, interpreter origin and CUDA, then supervises ComfyUI and checks its API and workflow nodes. It does not run the full installer verification or hash models. `--full` is retained as an alias for startup; use `./install/verify.sh` explicitly for maintenance. Browser access requires the existing checked SSH tunnel. Startup under three minutes is a target, not yet measured.

## A100 stabilization baseline

The first successful **4-second video on an NVIDIA A100 80GB** was reported by
the operator. This repository now targets ComfyUI **v0.3.46**, commit
`5d4cc3ba1b412b9acacd37fd23d59e0e1654f83c`, alongside the existing Python 3.11,
Torch 2.4.1+cu124, protected NVIDIA/Triton/CuPy stack, pinned custom nodes, and
SageAttention configuration. Do not replace these with latest releases.

The [v0.3.46 latent-format source](https://github.com/Comfy-Org/ComfyUI/blob/5d4cc3ba1b412b9acacd37fd23d59e0e1654f83c/comfy/latent_formats.py)
defines `Wan22`, which the pinned wrapper imports. The former v0.3.45 pin did
not define it. Both installation and verification now require the exact v0.3.46
commit; verification also imports `Wan22` from the installed checkout.

The default workflow disconnects `compile_args` from **both HIGH and LOW Wan
model loaders** and removes the unused `WanVideoTorchCompileSettings` node.
Apart from the duration update below, other links, dimensions, prompts, samplers, model names, LoRA
strengths, block swap, and attention settings are unchanged. This disables only
the wrapper's optional compilation path, not PyTorch or other components globally.
The A100 is compute capability 8.0; the pinned wrapper warns that FP8 E4M3
compilation below 8.9 may be unsupported. That is a **plausible explanation** for
the observed Inductor/Triton failure, not a proven diagnosis of the kernel error.
No model weights, dtypes, or CUDA dependencies were changed to work around it.

The current default uses **113 source frames** on `WanVideoImageToVideoEncode`
(node 156), replacing 65. RIFE remains **2×** and CreateVideo remains **32 FPS**:
the expected 225 interpolated frames yield approximately **7.03 seconds**.
Both model-loader compile inputs remain disconnected. This longer setting has
not yet been validated on a GPU and will require more generation time and may
use more memory than the previously reported 4-second run.

The managed Python must provide matching `Python.h` and `pyconfig.h`; the header check uses the active interpreter's sysconfig paths. Header presence alone does not prove compiler or GPU compatibility.

The successful pod's full environment and final workflow were not exported, so
this is a conservative reconstruction from the reported fixes. **One final GPU
validation is still required next session**; no new GPU generation was run here.

## Restore a persistent installation

Keep the network volume and attach it at `/workspace` on a compatible pod. Verify its identity, mount, free space, existing processes and checkout before writes. Reuse the existing interpreter, venv, models and outputs. Missing OS libraries or compiler tools are template prerequisites; diagnose them before any repair. Do not rebuild or delete an installation as a startup shortcut. Download verification preserves incomplete transfers and quarantines invalid files.

### Minimum GPU validation next session

- Verify A100 identity, compute capability 8.0, driver, free VRAM/disk, mount,
  Python headers, exact ComfyUI/custom-node revisions, protected snapshot, pip
  consistency, and full model checks. Save actual versions and logs.
- Require successful `Wan22`/diffusers imports, startup without custom-node
  import failures, API registration of every workflow node, and browser readiness
  through the existing SSH tunnel.
- Run one authorized I2V job with the unchanged saved parameters and both compile
  inputs disconnected. Monitor GPU memory/utilization and generation logs; check
  the saved video for valid decoding, duration, frame count, and visual output.
  If it fails, preserve the traceback and workflow before proposing any further
  change. Export the successful workflow and environment snapshot to the volume.
- Local graph, shell, header-fixture, safety, download-fixture, and dependency
  import tests do **not** establish actual GPU generation or compiler compatibility.

## Pod requirements

- A compatible Ubuntu template with required OS libraries, compiler, and root access or sudo for initial OS setup.
- An NVIDIA GPU and driver compatible with the pinned PyTorch 2.4.1 CUDA 12.4 wheels. This stack predates Blackwell; choose compatible hardware rather than assuming every RunPod GPU is supported.
- Sufficient persistent disk and VRAM for the 14B workflow, its two diffusion models, text encoder, LoRAs, and dependencies. Check actual model sizes before renting storage.
- HTTPS access to Ubuntu package servers, GitHub, PyPI, `download.pytorch.org`, Hugging Face, and its redirected artifact hosts. uv obtains a managed Python build over HTTPS.

## Install and start

From the toolkit checkout on the pod:

```bash
./bootstrap.sh                 # Install UI, custom nodes, and RIFE checkpoint
./start.sh                     # Start UI; large Wan model files may be absent
```

To install and check the complete supplied workflow:

```bash
./bootstrap.sh --with-models
./start.sh --full
```

Or download the Wan models later:

```bash
./install/models.sh
./install/verify.sh            # Full installation and model presence checks
```

`./install/verify.sh --basic` checks the installation without requiring workflow model files. Neither verification mode runs a video generation; full verification checks model presence, while the download commands verify model SHA-256 and size against Hugging Face LFS metadata. Rerun the installers to validate previously downloaded files.

The default ComfyUI directory is `/workspace/ComfyUI`. Set **exported** `COMFY_DIR` to use another directory. `COMFY_PORT` defaults to `8888`. Port **7777 is reserved for RunPod code-server** and is rejected by both launch and tunnel scripts. SSH tunneling needs no RunPod HTTP proxy change. If another service uses the server port, inspect it before choosing an explicitly approved alternative:

```bash
export COMFY_DIR=/workspace/ComfyUI
export COMFY_PORT=8888
./start.sh
```

### Connect from Linux Mint

Install/use Mint's `openssh-client`, `python3`, and `xdg-utils`. Copy the **current
pod's** SSH hostname, SSH port, username, and identity-file path from its connection
details. First verify the host fingerprint through a trusted channel and enroll
that host key with an ordinary SSH connection. The helper requires a known host
key and noninteractive key authentication; unlock an encrypted key with your SSH
agent first. Do not copy the private key to the pod.

After starting ComfyUI in a named tmux session on the pod, run this in the local
toolkit checkout, substituting the four current connection values:

```bash
./connect-comfyui.sh CURRENT_SSH_HOST CURRENT_SSH_PORT SSH_USER /path/to/identity
```

The helper uses `ssh -4 -N -T`, `ExitOnForwardFailure=yes`, and an explicit
`127.0.0.1:8888:127.0.0.1:8888` forward. It ignores SSH config forwarding rules
and retains strict host-key checking. It checks `/system_stats` and `/object_info`
through the tunnel, including every node type in the supplied workflow, before
running `xdg-open http://127.0.0.1:8888/`. Leave its terminal open; Ctrl-C closes
only its owned SSH process. It never opens or changes code-server.

If local port 8888 is occupied, the helper refuses to start and does not kill or
reuse the listener. Choose an explicit free local port, preserving server 8888:

```bash
./connect-comfyui.sh CURRENT_SSH_HOST CURRENT_SSH_PORT SSH_USER /path/to/identity --local-port 8889
```

Use `--remote-port` only when an approved server port differs from 8888.
`--timeout 60` controls the readiness deadline (maximum 600 seconds). On failure,
check the reported SSH log in `${XDG_STATE_HOME:-~/.local/state}/wan-cloud-toolkit`,
current SSH details, host-key enrollment, key-agent state, and remote startup log.
Private keys are referenced by path and are never read or logged by the helper.
SSH failure, timeout, missing nodes, or an occupied port prevents browser launch.
HTTP checks bypass proxy environment variables and stay on IPv4 loopback.

### Server readiness and import failures

`start.sh` refuses an occupied port or a detected existing ComfyUI process for
the same installation. It never kills an unrelated service. The selected
startup checks the persistent Python environment, required template tools and GPU.
Neither `--full` nor default startup runs full installation verification; use
`./install/verify.sh` for a deliberate maintenance check, including model presence
and the diffusers import. The launcher supervises its own ComfyUI process, streams output,
and retains a private startup log plus an exit/readiness status file under
`/workspace/wan-cloud-logs`. Keep running it inside tmux. Set `COMFY_LOG_DIR` to
another confirmed persistent location when necessary.

Startup succeeds only when the HTTP API responds and **all workflow node types**
are registered. `IMPORT FAILED`, custom-node import errors, and the specific
`module 'torch' has no attribute 'accelerator'` failure cause an explicit error.
An unhealthy process started by this launcher is terminated; existing processes
are left alone. `COMFY_START_TIMEOUT` defaults to 300 seconds and can be set up
to 600. A log line saying the server is listening alone is insufficient.

### Automatic performance reports

Normal `./start.sh --full` (and basic startup) now enables private, low-overhead
per-generation diagnostics automatically, including jobs submitted in the browser.
Reports, execution journals and GPU/system samples are saved under
`/workspace/wan-cloud-logs/performance/`, or `$COMFY_LOG_DIR/performance/`.
Existing console logs remain available. Reports persist with the retained network
volume when that path is on its verified mount; the pod's local disk is insufficient.

```bash
python3 tools/performance.py compare                        # Last 10 generations
python3 tools/performance.py compare /saved/performance --limit 20  # Offline
```

Set `COMFY_PERFORMANCE=0` to disable diagnostics, or
`COMFY_PERFORMANCE_INTERVAL=10` to adjust the default five-second sampling interval.
These exported settings do not change the workflow. Stage times are approximate
host wall times; VRAM maxima are sampled device usage, not exact Torch peaks.
Unknown dynamic values are identified rather than inferred from saved widgets.
See [performance diagnostics](docs/performance.md) for report examples, recovery,
measurement limits, privacy/storage safeguards and the next GPU validation checklist.
This implementation has only been tested locally with simulated data.

### Reproducible WanVideoWrapper dependency repair

`constraints/wan-python.txt` now pins the import-tested Python dependency set:
**diffusers 0.33.1, transformers 4.51.3, peft 0.17.0, accelerate 1.6.0,
huggingface-hub 0.36.2, and tokenizers 0.21.4**. New installations inherit these
constraints before ComfyUI/node requirements are resolved. The original
installed-wheel-derived Torch/NVIDIA/Triton/CuPy snapshot remains separate and
unchanged. Do not loosen it to satisfy a resolver error.

For an existing authorized installation, run `./install/compat.sh` in tmux with
persistent logging. This targeted repair requires the existing venv and a valid
protected snapshot. It checks installed packages for conflicting diffusers
requirements, combines the Python pins with the protected constraints, performs
a pip dry run, installs only the pinned Python compatibility set, and runs
protected-stack, pip consistency, and real diffusers import checks. It does not
check out Git revisions, download model files, or exercise CUDA. Stop on any
error; do not uninstall a conflicting package or upgrade Torch without approval.

The source audit and Python 3.11 test cover every explicit diffusers import in
pinned WanVideoWrapper source, including lazy loaders and Wan transformer classes.
`diffusers==0.33.1` alone was insufficient: an unconstrained install selected
Transformers 5.20.2, which requires Torch >=2.6 for model support. The tested
compatibility pins avoid that failure while keeping Torch 2.4.1+cu124.
See [dependency evidence and isolated regression procedure](docs/diffusers-compatibility.md).

These are CPU-side import and dependency checks, **not GPU compatibility proof**.
After repair, supervised startup must still load the actual wrapper and register
all workflow nodes before any separately authorized generation.

Upload an input image and load `workflows/Wan22-I2V-Remix.json` in ComfyUI. The workflow's saved image filename is an example and must be replaced with your uploaded image.

## Installation behavior

- ComfyUI and custom-node Git revisions are pinned. Dependency installations inherit the Torch constraints, and the node installer finishes with `pip check`, exact Torch/CUDA version checks, and an interpolation-node import check.
- Frame Interpolation uses its `requirements-no-cupy.txt` and configured backend. The default CuPy backend uses `cupy-cuda12x`; the GPU check exercises a small CuPy operation. The pod must provide working CUDA runtime/compiler libraries for this backend.
- RIFE is stored under the node's configured `ckpts_path`, in its `rife` subdirectory (default `ckpts/rife/rife47.pth`). The former `models/rife47.pth` location is no longer used.
- Downloads remain in `.part` files until size and SHA-256 verification succeeds. Rerun a failed install to resume an interrupted transfer. Existing final files are also checked before being reused. Missing authoritative metadata causes a failure rather than accepting an unverified model.
- Third-party Python dependencies are not fully locked. A future incompatible dependency release can still make resolution fail; constraints prevent silently replacing the required Torch stack.

### Dependency and download safeguards

The installer requests exact `+cu124` Torch wheels and captures the installed
NVIDIA and Triton versions from that wheel environment into
`wan-cloud-constraints.txt`. The capture validates installed package requirements;
it does not copy CUDA 12.1 versions from the default PyPI Torch metadata.
ComfyUI and custom-node dependency installations inherit these constraints.
The configured CuPy backend uses `cupy-cuda12x==13.3.0` (Python 3.11 wheel,
CUDA 12.x, NumPy `>=1.22,<2.3`), then adds its exact installed version to the
snapshot. Conflicting CuPy distributions and changes to the protected package
set fail verification. No CUDA driver or system toolkit version is changed.
Other third-party dependencies remain unlocked and can still cause a resolver
or runtime failure; the installer must stop rather than loosen constraints.

Shared model metadata verification follows redirects using HEAD requests only,
requires final HTTP 200, and compares final Content-Length with authoritative
Hugging Face SHA-256/size metadata. Signed artifact URLs are not logged.
Custom nodes and basic compatibility verification now precede the large Wan
model downloads. RIFE is still downloaded by the node installer after its
dependency checks. System prerequisites now include tmux; persistent session
and log operation is documented in `AGENTS.md`.

## Local regression checks

These checks need Python 3, Bash, curl, and wget, but no GPU or model downloads:

```bash
python3 -m unittest discover -s tests -v
for script in *.sh install/*.sh lib/*.sh; do bash -n "$script" || exit; done
```

The tests exercise interrupted/resumed downloads, checksum failures, existing corrupt files, bootstrap verification modes, and startup failure handling using temporary fixtures and a local HTTP server. Full installation and generation must additionally be tested on the selected RunPod template and GPU.
