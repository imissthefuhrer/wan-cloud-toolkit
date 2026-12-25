# Deploy the Wan Global Volume experiment

You select and rent the GPU in the Runpod console. The same template handles
first-time seeding and future launches. The [design and compatibility comparison](global-volume-experiment.md)
explains the pinned stack.

## Private template settings

Open the [Runpod template creation page](https://docs.runpod.io/pods/templates/create-custom-template)
to review the settings of the existing private template `h092gwdlgt`.

| Field | Value |
| --- | --- |
| Name | `WAN 2.2 Global` |
| Template type | GPU Pod, private |
| Container image | `ghcr.io/imissthefuhrer/wan-cloud-toolkit-global@sha256:bd20b301ef9c86c9b48df2995a29732a1a62e288fc10da3c15092c0c0ad4838d` |
| Registry authentication | None. The GHCR image is public. |
| Container start command / entrypoint override | Empty. Use the image entrypoint. |
| Container disk | 100 GB |
| Volume disk | None / 0 GB |
| Regional network volume | None |
| HTTP ports | `8888` |
| TCP ports | `22` (image starts SSH). RunPod SSH launcher and Jupyter disabled |
| `WAN_BROWSER_PASSWORD` | `{{ RUNPOD_SECRET_wan_browser_password }}` referencing a Runpod Secret with a unique password of 20–72 ASCII characters. |
| `WAN_MODE` | `seed`. Keep this value on first and subsequent launches. |

Runpod Secret references and registry credentials are documented in
[template environment variables](https://docs.runpod.io/pods/templates/environment-variables)
and [credentials](https://docs.runpod.io/get-started/credentials).
The template deliberately leaves GPU selection to the operator.

The public image contains the software and model manifest. The browser is
password-protected. Before deploying, create a Runpod Secret named
`wan_browser_password` in the **Secrets** tab of
[Credentials](https://docs.runpod.io/get-started/credentials), then use the
secret reference exactly as shown above.

Published Linux amd64 version:
`ghcr.io/imissthefuhrer/wan-cloud-toolkit-global:git-05b77695c9c622741ca50fe25835e2b76978fa46-51744110220-1`.
[GitHub Actions build 51744110220](https://github.com/imissthefuhrer/wan-cloud-toolkit/actions/runs/51744110220)
verified the registry manifest by digest after publishing. The image builds
passed the pinned dependency and diffusers checks. With networking disabled,
the CPU container passed the real ComfyUI startup, canonical workflow node,
HTTP readiness, browser authentication and WebSocket tests. The local
regression suite and the two separately enabled source/import checks passed.
A local CPU run also verified that the configured model folders populate the
canonical workflow's model dropdowns. The Runpod proxy, Global Volume and CUDA
generation paths require a later authorized Pod test. The runtime layers are about 8.03 GB
compressed. The five-minute goal includes pulling these layers on a cold host,
so verify that separately from the application startup time.

## Get the experimental branch on Linux Mint

Run this from your existing clone. Git creates a sibling directory with the
experimental branch while leaving your current branch, pending edits and
untracked files in place. If the sibling directory already exists, choose a
different unused name.

```bash
cd "$HOME/Projects/wan-cloud-toolkit"
git fetch origin refs/heads/experiment/runpod-global-volume:refs/remotes/origin/experiment/runpod-global-volume
git worktree add --detach ../wan-cloud-toolkit-global-volume origin/experiment/runpod-global-volume
cd ../wan-cloud-toolkit-global-volume
git status --short --branch
```

The detached worktree uses the fetched branch tip for deployment instructions.
No local Docker build or SSH tunnel is required.

## Select the GPU and attach storage

1. Open **Pods → Deploy**, select **Secure Cloud**, and manually select one
   on-demand GPU. Prefer at least **90 GB of allocatable system RAM**. The
   latest RAM-filtered MCP check showed **L40S 48 GB** at **$1.09/h**, with a
   **94 GB** catalog RAM minimum and low stock in `US-MO-1` and `OC-AU-1`.
   Two hours plus the 100 GB container disk is approximately **$2.21**,
   before Global Volume requests and any account storage overage. The
   cheaper L40 48 GB at $0.82/h was out of stock in that check. If it returns
   with adequate RAM, two hours plus container disk is approximately $1.67.
   Confirm the actual allocation and final rate before deploying.
2. Choose the private template. In **Storage → Persistent storage → Add volume**,
   select the existing Global Volume **Wan-Models** and explicitly set its
   mount path to **`/mnt/wan-models`**. This requires no regional network
   volume. Review the final bill in the Summary before clicking Deploy.
   [Runpod Pod deployment](https://docs.runpod.io/get-started) ·
   [Global Volume attachment](https://docs.runpod.io/storage/globalvolume/globalvolume-pods)
3. Leave `WAN_MODE=seed` on every rental. On the first launch, the
   entrypoint downloads missing models, verifies them and writes the
   completion manifest. It then starts ComfyUI automatically. Use one Pod that
   can seed this volume at a time until the Console reports publication. The
   first seed transfers 36.82 GB of models, then writes and verifies them
   on the volume, so allow extra time for that first launch.
4. In the Pod's **Connect → HTTP Services**, open port **8888** once the log says
   the workflow nodes are ready. Sign in with username **`wan`** and the
   browser secret. The stock editor opens with the canonical workflow in the
   **Workflows** panel. Upload the input image, and save videos back to your
   workstation before stopping the Pod. No terminal is required for browser
   use, seeding, or normal startup. Browser auth fronts the API and WebSocket
   as well as the editor.

### Logs and emergency access

Select a public IP for direct SSH. Under Pods → Logs, use System for image pulls
and Container for startup. Check for [SSH] and compare the host fingerprint
before accepting the key in Connect → SSH over exposed TCP. Use the mapped
external port and the local private key matching your RunPod account key.
The image reads PUBLIC_KEY at boot. Missing keys produce a warning and allow
normal startup. Watch for [READY] COMFYUI READY before opening HTTP 8888.
[FAILED] identifies the stage. [RECOVERY] means SSH is available while the
application is down and the Pod continues billing. Inspect /var/lib/wan/comfy.log
if ComfyUI reached startup.

### Seeding and restart behavior

The image includes a manifest for the exact seven files (36.82 GB). It checks
the exact mount at `/mnt/wan-models`. Seed mode uses the existing verified
Hugging Face downloader on local disk. A failed source transfer retries with
its byte-range `.part` during that Pod's lifetime. A failed or replaced seed
Pod can resume at file boundaries, reusing objects already verified on the
Global Volume. An interrupted upload of a single object restarts that upload
because this mount does not provide atomic rename or safe append. The uploader
verifies the local file and re-reads the destination SHA-256 before publishing
`complete.json` last. It does not promote an incomplete set.

If a seed fails, retain the Console log and retry with the same volume and
template. An unrecognized or malformed marker requires inspection.
On every later launch, `seed` mode recognizes the published manifest and
checks only its contents and the expected file sizes. It does not hash weights,
download them again or reinstall packages. The primary model copy stays on
the Global Volume. The local container holds software, runtime logs and output.
[Global Volume filesystem details and request pricing](https://docs.runpod.io/storage/globalvolume/overview)

### Later validation

L40 and L40S are Ada, within the pinned CUDA stack's hardware family.
48 GB capacity and the host RAM headroom still need a real workflow test.
The A40 and RTX 6000 Ada did not appear in the 90 GB minimum-RAM inventory.
RTX A6000 at $0.69/h appeared in the 60 GB query with a 62 GB minimum and
did not appear in the 90 GB query. Prior 50 GB host tests in
[this repo](a6000-memory.md) motivated the extra headroom. Recheck stock and
actual allocation when renting. Exclude Blackwell MIG on the pinned stack.
[NVIDIA L40 specs](https://www.nvidia.com/en-us/data-center/l40/) ·
[Runpod pricing](https://www.runpod.io/pricing)

For the separately approved test, use `WAN_MODE=validate` on preseeded
storage. It runs the dependency and GPU checks once before starting and uses
ComfyUI's `--cache-none` for the consecutive-generation pair so that the second
queue executes the workflow again. Keep the workflow and input fixed.
Use the Console for model-load and execution timings and download each output
to check frame count, playback, and duration. Capture peak system RAM and VRAM,
wall-clock time from Deploy to browser, and the timing of both generations.
Then exercise a cold routine `seed` startup on the completed model set to measure the under-five-minute
target without the validation checks. A repeat on another data center with the
same volume demonstrates portability. Queue generations yourself in the browser.
