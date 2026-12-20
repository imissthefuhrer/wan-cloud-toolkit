# Runpod Global Volume experiment

Investigation snapshot: 2026-12-20. Branch: `experiment/runpod-global-volume`.
This is an implementation proposal. Cloud inventory reads used the Runpod MCP;
model sizes came from the repository's HEAD-only Hugging Face verifier. The
canonical workflow, dependency pins, and existing startup path are unchanged.

## Image decision

Use a prebuilt image directly only if its immutable release contains the pinned
stack and starts with everything executable on container disk. The maintained
options reviewed below miss that bar. The closest third-party image matches
Python and the CUDA family, but changes Torch and ComfyUI. The proposed fallback
is one build of a small-scope derivative of a maintained NVIDIA developer image.
It builds the existing stack once for reuse across rentals.

| Image / source | Python | Torch / CUDA | ComfyUI and nodes | Assessment |
| --- | --- | --- | --- | --- |
| Toolkit baseline | 3.11 | 2.4.1+cu124 / 12.4 | v0.3.46 at `5d4cc3ba1b412b9acacd37fd23d59e0e1654f83c`, stock frontend 1.23.4, five pinned node repos | Preserve this runtime and GUI. |
| [Runpod official 4.2.1](https://github.com/runpod/containers/tree/main/official-templates/comfyui), MCP template `g6myiqh683` | 3.12 | 2.13.0 / 13.2 in the current template. Its 12.8 and 13.0 sibling tags use Torch 2.10.0. | v0.48.0. Bundled KJNodes is `2a64f592a9b2`; Manager, Civicomfy and RunpodDirect are also included. The other four pinned node repos are absent from the bundle. | Browser auto-start and authentication are useful precedents. Breaking stack differences and a workspace bootstrap make it unsuitable as shipped. |
| [Ashley Kleynhans `ashleykza/comfyui` cu124-py311 family](https://github.com/ashleykleynhans/comfyui-docker) | 3.11 | 2.6.0 / 12.4.1 | v0.39.0; the documented image does not establish our node revisions. | Closest third-party Python/CUDA match. Replacing its app and Torch at boot defeats the purpose. The documented ports also put Jupyter on 8888. |
| [YanWenKun `yanwk/comfyui-boot:cu126-megapak`](https://github.com/YanWenKun/ComfyUI-Docker) | 3.12 | 2.9.1 / 12.6 | Bundled ComfyUI and many nodes. The documented tag is not a contract for our exact ComfyUI and node revisions. | Faster starting point for a modern stack, with multiple pin changes here. The 13.0 Megapak moves to Python 3.13 and Torch 2.11.0. |
| [mmartial `comfyui-nvidia-docker`](https://github.com/mmartial/ComfyUI-Nvidia-Docker) | Image/OS dependent; no fixed 3.11 contract for the documented Ubuntu 24.04 family | Configurable at startup with `TORCH_LOCK`; current documented default tag uses CUDA 12.9 | First run clones ComfyUI, creates a venv and installs Manager/dependencies. Our five revisions are not supplied as a tested bundle. | A configurable installer, with the initial installation recurring on fresh container disks. |

The official 4.2.1 CUDA 13.2 image's registry digest at review was
`sha256:9c6f01f26bcb61e5235dc2c5e975232ca4655fba3aa9e9ae6388bc17db493f68`.
The MCP changelog says recent versions can start with a Global Volume at
`/workspace` by rebuilding the venv on container disk each start. Hand-installed
packages and dependencies from a node's `install.py` are lost in that mode.
The [storage guide](https://docs.runpod.io/storage/globalvolume/overview#limitations)
still warns about the official template on a primary Global Volume. The proposed
separate model mount avoids dependence on either behavior.

The old `archive/runpod-docker-experiment` branch is a reference for build and
readiness checks. Its Dockerfile bakes OS dependencies but expects a preexisting
venv, application and nodes under `/workspace`. Do not merge that deployment
design into this experiment. Use its ideas for image validation and logging.

### Runtime to bake into the image

- Use the public `nvidia/cuda:12.4.1-devel-ubuntu22.04` Linux amd64 base with
  platform manifest `sha256:5645fec64549cc35930eee9d85aafd2b0006c0c3f22632be5a1d85e2604e9749`
  as the proposed build input. Match the active Python 3.11 headers, compiler,
  NVRTC, ffmpeg and system libraries. Use the repository's managed Python
  layout and capture its exact build when locking the image.
- Keep Torch 2.4.1+cu124, torchvision 0.19.1+cu124 and torchaudio 2.4.1+cu124,
  with the protected NVIDIA/Triton wheel inventory, SageAttention 1.0.6 and
  CuPy `cupy-cuda12x==13.3.0` for RIFE. Retain `constraints/wan-python.txt`,
  including diffusers 0.33.1, Transformers 4.51.3, PEFT 0.17.0, Accelerate
  1.6.0, Hub 0.36.2 and tokenizers 0.21.4.
- Bake the pinned ComfyUI and frontend plus WanVideoWrapper `e926f7a0`,
  KJNodes `ffd4d1c908af896ed720d2edcd5cd151e5a06e70`, Easy-Use `a1b402b`,
  Custom-Scripts `aac13aa7ce35b07d43633c3bbe654a38c00d74f5` and
  Frame-Interpolation `a969c01dbccd9e5510641be04eb51fe93f6bfc3d`. Resolve
  abbreviated commits to full SHAs in the build manifest. Bake the existing
  workflow JSON byte for byte and make it available in ComfyUI's workflow list.
- Separate GPU-free install steps from GPU checks and model downloads for the
  image build. The existing node installer runs GPU checks and downloads RIFE.
  Reuse its revision/constraint logic and the protected-stack verifier, and
  capture the wheel snapshot from an explained, verified installation.
  Build-time gates include matching headers, pip consistency, the protected
  stack, the actual CPU-side diffusers/Wan22 import checks where supported,
  workflow hash, node source revisions and model-path/entrypoint checks. Record
  GPU-only checks as pending. Publish privately by immutable digest only after
  review. No startup apt, pip, Git updates, dependency repairs or model downloads.

## Volume layout and size

Read-only MCP inventory found one Global Volume named `Wan-Models`. The API
returned identity metadata but no object inventory, byte usage or billing total.
Reuse that named volume after confirming it is the intended volume and checking
its contents and available account allowance. There is no need to create a
second one to validate this design.

| Required file | Destination relative to model-set root | Bytes |
| --- | --- | ---: |
| `Wan2.2_Remix_NSFW_i2v_14b_high_lighting_v2.0.safetensors` | `diffusion_models/` | 14,291,272,136 |
| `Wan2.2_Remix_NSFW_i2v_14b_low_lighting_v2.0.safetensors` | `diffusion_models/` | 14,291,272,136 |
| `nsfw_wan_umt5-xxl_fp8_scaled.safetensors` | `text_encoders/` | 6,735,887,993 |
| `Wan2.2-Lightning_I2V-A14B-4steps-lora_HIGH_fp16.safetensors` | `loras/` | 613,561,776 |
| `Wan2.2-Lightning_I2V-A14B-4steps-lora_LOW_fp16.safetensors` | `loras/` | 613,561,776 |
| `wan_2.1_vae.safetensors` | `vae/` | 253,815,318 |
| `rife47.pth` | `rife/` | 21,344,827 |
| **Total** | | **36,820,715,962** |

The exact required files use **36.82 GB (34.29 GiB)**. That leaves **63.18 GB**
of the account's 100 GB allowance before other objects, assuming decimal GB.
Inputs, outputs, caches and incidental downloads are excluded. The allowance is
shared across Global Volumes. Excess storage is $0.09/GB-month. From the first
request, Class A (writes, creates and lists) costs $0.005/1,000 and Class B
(reads and metadata) costs $0.0005/1,000. Compare actual operation charges after
the test. Keep the existing deployment and any data intact until independent
validation and an explicit decision on retirement. [Runpod pricing and limits](https://docs.runpod.io/storage/globalvolume/overview#storage-costs)

Use a Secure Cloud GPU Pod with `Wan-Models` at `/mnt/wan-models` and no regional
network volume. The custom mount keeps it clear of the conventional `/workspace`
path. Store the image's ComfyUI, venv and nodes under `/opt/wan`, and place
runtime state, caches, input, output and diagnostic logs on container disk under
`/var/lib/wan`. Export finished videos and diagnostic artifacts before stopping
the Pod. A dedicated local cache at `/var/lib/wan/model-cache` is disposable.
[Runpod Pod mount configuration](https://docs.runpod.io/storage/globalvolume/globalvolume-pods)

The published Global Volume path is `/mnt/wan-models/modelsets/<manifest-id>/`.
Use ComfyUI's `--extra-model-paths-config` to register the `diffusion_models`,
`text_encoders`, `vae` and `loras` directories. The pinned WanVideoWrapper uses
these folder keys. Expose the verified RIFE object at the pinned interpolation
node's `ckpts/rife/rife47.pth` through a link on **local** disk, and check that
the node resolves it without starting its downloader. In cache mode use the
same directory structure on the local disk. The same workflow works in either
case, with no edits to filenames or node parameters.
[Pinned WanVideoWrapper loader](https://github.com/kijai/ComfyUI-WanVideoWrapper/blob/e926f7a0/nodes_model_loading.py) · [Pinned RIFE configuration](https://github.com/Fannovel16/ComfyUI-Frame-Interpolation/blob/a969c01dbccd9e5510641be04eb51fe93f6bfc3d/config.yaml)

### One-time seeding

Runpod documents no S3-compatible API for Global Volumes. Plan a separately
authorized seed operation from a GPU Pod with the volume mounted. Use verified
existing copies if available, otherwise fetch only the exact pinned files to
local staging with the existing download verifier. Run its size and SHA-256
verification before upload. Do not point the repo's downloader directly at the
Global Volume because `.part` promotion relies on `mv`.

Copy the verified files once, under a new manifest-specific prefix, with one
writer. Verify destination sizes and SHA-256 after close, then write a small
completion manifest last with paths, bytes and authoritative hashes. Wait for
the full set to be visible before production startup. The pointer to the
accepted manifest goes in the private template. Fail readiness on a missing
manifest, wrong mount, or missing/size-mismatched models. Keep existing prefixes
intact if a transfer is interrupted. Recheck hashes on initial publication and
when objects change or corruption is suspected. Global Volume directory entries
may briefly be stale and atomic rename and file locking are unavailable.
[Runpod Global Volume limitations](https://docs.runpod.io/storage/globalvolume/overview#limitations)

## Automatic browser startup and loading performance

Use a private Runpod Pod template that starts the image entrypoint automatically.
ComfyUI listens on loopback `8188`; an authenticated reverse proxy is the sole
exposed service on `8888/http`, with WebSocket proxying and a password supplied
via Runpod Secrets. Keep code-server port 7777 reserved. The proxy serves a
starting response until the entrypoint confirms the mount and model manifest,
loads ComfyUI, and checks valid `/system_stats` and every canonical workflow node
in `/object_info`. Capture process status and import failures. Require external
authentication, the same API checks and WebSocket connectivity through the
Runpod Connect link before accepting browser readiness. The operator can then
open the stock editor, upload the approved input and queue the workflow there.
[Runpod connection options](https://docs.runpod.io/pods/connect-to-a-pod) · [Runpod Secrets](https://docs.runpod.io/pods/templates/environment-variables)

- Target **under 300 seconds from Deploy to usable authenticated GUI**, with
  preseeded models. Record scheduler/image pull, container entrypoint, model
  listing, internal API readiness and external browser readiness separately.
  Record first model load and first finished video separately. Include an
  uncached image start before claiming the cold target; repeat on another data
  center later to demonstrate portability if approved.
- Start with direct mounted reads. Safetensors loads can touch nonsequential
  ranges or fault pages on first access. The pinned ComfyUI loader uses
  `safetensors.safe_open`, and the pinned wrapper also calls it directly on
  some paths. Treat `--disable-mmap` as a separate change to evaluate only if
  warranted, since the pinned flag can copy tensors after opening them and
  doesn't govern all wrapper calls. Expect mount-specific latency and check for
  I/O errors, stalls, and unexpected CPU RAM or cgroup memory pressure. Runpod
  documents readahead and host buffering, without a minimum throughput for this
  workload. [Pinned loader](https://github.com/Comfy-Org/ComfyUI/blob/5d4cc3ba1b412b9acacd37fd23d59e0e1654f83c/comfy/utils.py) · [Runpod request and cache behavior](https://docs.runpod.io/storage/globalvolume/overview#request-costs)
- If direct reads fail or delay jobs materially, use a second profile with a
  sequential, bounded copy to local storage, verify against the accepted
  manifest and make the completed local cache available via local atomic rename.
  Measure copy plus load time as well as repeat generations. The full set would
  take roughly 368, 184 or 92 seconds of transfer alone at 100, 200 or 400 MB/s.
  Those figures are arithmetic, not throughput forecasts. Keep the copy off the
  direct profile's boot path. For the cache profile, the browser can open with a
  visible cache status while queuing is gated; report time to queue readiness
  separately and count any cache delay when evaluating the five-minute goal.
- At startup avoid whole-model hashing, package enumeration and installer
  verification. Validate image identity and exact dependencies at build/release,
  file integrity at seeding, and API/model presence at boot. Run full verification
  deliberately before the authorized GPU validation, using the container layout.
  Save GPU utilization, VRAM, host and cgroup RAM, model loading times, I/O
  errors, and output evidence using the existing diagnostics where practical.

## Configuration for review and later GPU validation

| Setting | Proposed initial validation value |
| --- | --- |
| Pod | One Secure Cloud on-demand GPU. User selects GPU in Runpod Console and reviews final hourly total before Deploy. Template has no GPU selection baked in. |
| First GPU | A100 SXM 80 GB, 117 GB catalog minimum system RAM, $2.19/h GPU rate. MCP showed high stock at `US-MD-1` and low stock at `EUR-IS-1`, `US-KS-2`, `US-MO-1`, `US-WA-1`. Verify actual host driver and available RAM on allocation. |
| Second choice | A100 PCIe 80 GB, 117 GB catalog minimum RAM, $2.09/h GPU rate, low stock at `CA-MTL-3` and `EU-RO-1`. Different form factor means a separate result. No Blackwell on the pinned stack. |
| Storage | Start with 100 GB of container disk for unpacked image, staging/cache, runtime state, logs and outputs. Confirm actual unpacked footprint and headroom before finalizing the configuration. No local persistent volume disk or regional network volume. Attach `Wan-Models` at `/mnt/wan-models`. |
| Image and port | Private approved `linux/amd64` image by digest, automatic entrypoint, `8888/http` only. |
| Estimated initial budget | A100 SXM $2.19/h plus about $0.014/h for 100 GB container disk at $0.10/GB-month over 730 hours. Allow up to two hours in the proposed first test window, about **$4.41** for compute and disk, plus separately metered Global Volume requests and any account storage overage. Seeding may use part of that window; stop at the approved limit if work remains and review a revised estimate. |

Use [Runpod's deployment Summary](https://docs.runpod.io/get-started) for final
pricing and review time. [Billing rates](https://docs.runpod.io/accounts-billing/billing)

After separate authorization for seeding, deployment and GPU generation:

1. Confirm exact mount identity and capacity, GPU and driver, local disk and
   free VRAM, model manifest provenance and immutable image digest. Run the
   one-time full check for the image and capture installed versions, actual
   node imports and a small CuPy GPU check. Establish browser/API readiness.
2. Queue two actual, consecutive full executions of the unchanged canonical
   workflow in the same ComfyUI process. Use the approved original input and
   recorded workflow settings. Confirm through execution events that the second
   run really samples anew. If caching short-circuits the graph, use a documented
   cache-invalidation procedure that keeps the process running and graph
   parameters intact, and repeat the pair. Keep the 832×480 dimensions, 113
   source frames, 2× RIFE, 32 FPS and both disconnected `compile_args` inputs.
3. Require both outputs to decode as playable H.264 videos, with 832×480,
   32 FPS and approximately 225 frames / 7.03 seconds. Record actual frame
   count, duration, model-load and total time, peak VRAM/RAM, idle recovery and
   visual inspection. Retain artifacts from failures. If local cache is needed,
   repeat the two-job test on that profile before calling it compatible.
4. Export evidence before the approved session ends. A successful browser check
   establishes HTTP readiness. Two successful GPU jobs establish compatibility
   for that image, GPU and loading profile. A measured redeploy in another
   approved data center is the portability check. Preserve the old route for
   rollback and avoid any automatic promotion, upgrade or resource deletion.
