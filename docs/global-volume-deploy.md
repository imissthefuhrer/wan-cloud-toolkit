# Deploy the Wan Global Volume experiment

Use this only after approving the image, GPU rate, and test budget. The
[design and compatibility comparison](global-volume-experiment.md) covers
the baseline and why this branch bakes the pinned stack. There is no
automatic Runpod deployment in this branch.

## Private template settings

Open the [Runpod template creation page](https://docs.runpod.io/pods/templates/create-custom-template)
and create a private GPU Pod template with these values.

| Field | Value |
| --- | --- |
| Name | `Wan 2.2 Global Volume experiment` |
| Template type | GPU Pod, private |
| Container image | `ghcr.io/imissthefuhrer/wan-cloud-toolkit-global@sha256:c85c8b0b269a0793c615900325955d94ce563247100e5732c446bf43f3a1f715` |
| Registry authentication | Leave empty if you explicitly approve using the current publicly pullable software image. For a future private image, select a Runpod registry credential with a GitHub personal access token (classic) scoped to `read:packages`. Keep this separate from the browser secret. |
| Container start command / entrypoint override | Empty. Use the image entrypoint. |
| Container disk | 100 GB |
| Volume disk | None / 0 GB |
| Regional network volume | None |
| HTTP ports | `8888` |
| TCP ports, SSH and Jupyter | None / disabled |
| `WAN_BROWSER_PASSWORD` | `{{ RUNPOD_SECRET_wan_browser_password }}` referencing a Runpod Secret with a unique password of 20–72 ASCII characters. |
| `WAN_MODE` | `serve` by default. Override on the Deploy screen only when seeding or validating. |

Runpod Secret references and registry credentials are documented in
[template environment variables](https://docs.runpod.io/pods/templates/environment-variables)
and [credentials](https://docs.runpod.io/get-started/credentials).
The template deliberately leaves GPU selection to the operator.

GHCR allowed anonymous manifest access after both the initial publication and
a second republish without the association label. The two packages contain
software and the model manifest, without workflow model weights or credentials.
The digest in the template table is the original CPU-tested release. Treat
private distribution as pending GitHub package administrator setup. GitHub
documents that a public package cannot be converted back to private.
[GitHub package visibility](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility#configuring-visibility-of-packages-for-your-personal-account)

To publish a private replacement, configure a new private GHCR package and
grant this repository Actions write access. Set repository variables
`WAN_PRIVATE_IMAGE` (the fully qualified package path) and
`WAN_PRIVATE_IMAGE_VERIFIED_REF` (an existing digest in that package). Push a
release commit whose message contains `[publish-global-image]` and changes
an image build input. The branch workflow verifies authenticated pull and
anonymous denial on the existing digest before building, then rechecks the
new digest after pushing. Keep the Runpod template and its browser password
private independently of registry visibility.

Published Linux amd64 version:
`ghcr.io/imissthefuhrer/wan-cloud-toolkit-global:git-79f9d1f80000f8a53d99c184bba9a9462ae31926-50648076688-1`.
[GitHub Actions build 50648076688](https://github.com/imissthefuhrer/wan-cloud-toolkit/actions/runs/50648076688)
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

## Select the GPU and attach storage

1. Open **Pods → Deploy**, select **Secure Cloud**, and manually select one
   on-demand GPU. The recommended first test is **L40 48 GB**, with at least
   **90 GB actual allocatable host RAM**. In the latest RAM-filtered MCP read,
   `US-KS-2` showed low stock, a 250 GB catalog minimum, and **$0.82/h** for the
   GPU. Verify the RAM and final rate in the selector. With about $0.014/h for
   100 GB of container disk, two hours costs approximately **$1.67**, plus
   Global Volume requests and any shared quota overage. The fallback is
   **L40S 48 GB**, seen at **$1.09/h** with a 94 GB minimum and low stock at
   `EUR-IS-2` and `OC-AU-1` in the same read.
2. Choose the private template. In **Storage → Persistent storage → Add volume**,
   select the existing Global Volume **Wan-Models** and explicitly set its
   mount path to **`/mnt/wan-models`**. This requires no regional network
   volume. Review the final bill in the Summary before clicking Deploy.
   [Runpod Pod deployment](https://docs.runpod.io/get-started) ·
   [Global Volume attachment](https://docs.runpod.io/storage/globalvolume/globalvolume-pods)
3. For a first approved seed on an empty/unseeded volume, set `WAN_MODE=seed` in
   that Pod's template overrides. Use exactly one seed writer at a time. Its
   Console log reports file verification and the published model-set ID.
   After it succeeds the same container starts ComfyUI. Keep `WAN_MODE=serve`
   for routine rentals.
4. In the Pod's **Connect → HTTP Services**, open port **8888** once the log says
   the workflow nodes are ready. Sign in with username **`wan`** and the
   browser secret. The stock editor opens with the canonical workflow in the
   **Workflows** panel. Upload the input image, and save videos back to your
   workstation before stopping the Pod. No terminal is required for browser
   use, seeding, or normal startup. Browser auth fronts the API and WebSocket
   as well as the editor.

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

If a seed fails, retain the Console log and relaunch in seed mode only within
the approved budget. An unrecognized or malformed marker requires inspection.
A successful rerun against a published set only checks metadata. Normal
`serve` mode checks the baked manifest, exact paths and file sizes, and never
reads all model bytes for integrity or downloads any models. Reserve integrity
checks for seeding and deliberate repairs. The primary model copy stays on the
Global Volume. The local container holds software, runtime logs and output.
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
Then exercise a cold routine `serve` startup to measure the under-five-minute
target without the validation checks. A repeat on another data center with the
same volume demonstrates portability. GPU generation must be approved and run
manually through the browser.
