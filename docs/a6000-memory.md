# A6000: 48GB VRAM / 50GB system RAM investigation

Local preparation only. Neither experimental workflow has been GPU-tested.
Pod selection, launch, termination and spending remain the operator's decisions.
The previous EU-SE-1 volume was deleted. The operator will choose a new volume and pod; installation and GPU work require separate authorization. Preserve these local diagnostics and experimental workflows on the new volume.

## Prepared settings

- `workflows/Wan22-I2V-Remix-blocks-12-experimental.json`: comparison baseline.
- `workflows/Wan22-I2V-Remix-blocks-8-experimental.json`: target experiment.

Each is a copy of the canonical workflow with **only** node 128's requested swap
count changed. The canonical file remains at 20. Both loaders retain
`load_device=offload_device`, both samplers retain `force_offload=true`, and
nonblocking transfers/prefetch remain disabled/zero. Compilation stays
disconnected, external Lightning LoRAs stay bypassed. Precision, checkpoints,
SageAttention, sampling, image-dependent resolution, 113 source frames, RIFE 2x,
32 FPS and save settings remain unchanged. These copies reconstruct a 12/8
comparison; they are not an export of the terminated pod's final graph.

Recommended candidate: 8 swaps **after** a measured 12-swap admission check.
Keep the other settings above fixed so the comparison answers one question.
Do not move both checkpoint dictionaries to GPU or disable both offload flags.

## Why 8 swaps is plausible, but not proven safe

The pinned 14B architecture uses 40 blocks, width 5120, and a typical feed-forward
width of 13824. Eight self/cross-attention matrices plus two feed-forward matrices
give approximately `8*5120^2 + 2*5120*13824 = 351,272,960` weight elements per block.
An image cross-attention variant adds two more 5120-square matrices. Biases,
normalization, modulation, scale tensors and runtime temporaries are additional.
The installed header determines which variant and storage types actually apply.

Moving four blocks from CPU to GPU is roughly **1.3–1.5 GiB at one-byte weight
storage, or 2.6–3.0 GiB at two-byte storage, per active model**. This is a weight
estimate, not a peak prediction. It does not count activations or concurrent model
residency. A snapshot of 29 GiB at 12 swaps suggests around 30–32 GiB at the same
stage with 8; it does not establish a whole-job peak or RAM saving.

The ordinary sampler initializes requested swaps minus one: 12 becomes 11 and
8 becomes 7. Initial weight placement and patched paths differ. Both cases move
four additional blocks; retain the actual wrapper block-swap logs.

After the operator launches a pod and authorizes inspection, read the installed
headers without loading tensors or initializing CUDA:

```bash
python3 tools/memory_diagnostics.py headers \
  /workspace/ComfyUI/models/diffusion_models/Wan2.2_Remix_NSFW_i2v_14b_high_lighting_v2.0.safetensors \
  /workspace/ComfyUI/models/diffusion_models/Wan2.2_Remix_NSFW_i2v_14b_low_lighting_v2.0.safetensors
```

This reports stored bytes by dtype, block count, selected architecture shapes,
and the four-block delta for both placement conventions. It reads a bounded JSON
header only and does **not** replace integrity verification. FP16 base precision
does not prove FP16 checkpoint storage: the wrapper auto-detects FP8 weights.

## Retention and cleanup choices

The pinned wrapper keeps checkpoint tensors in `patcher.model['sd']`. With CPU
loading these can coexist with GPU execution weights and CPU copies produced by
swapping/offloading. Same-device assignments may share storage. Safetensors can
also use file-backed mappings, so adding dictionary sizes is not a RAM-usage
measurement. Both HIGH and LOW loader objects can remain cached between jobs.

Ordinary `force_offload` moves execution weights to CPU; the patched-linear path
can instead replace parameters with empty meta tensors. The retained checkpoint
dictionary is separate. Reducing swaps does not discard it. `main_device` would
move that dictionary's initial storage to GPU, which can create overlapping GPU
residency of the two models. Unmerged LoRAs can override that selection back to
CPU; the supplied LoRAs are bypassed. Do not change loading/offload policy before
the measured timeline identifies which residency is expensive.

ComfyUI's normal model unloading targets its GPU model manager; it does not
selectively delete Wan's CPU checkpoint dictionary. CUDA cache clearing and Python
GC cannot free live tensors still referenced by execution caches. The classic
executor retains unchanged model results and removes obsolete signatures at the
next prompt; this does not prove an unlimited accumulation of old video frames.

There is no verified native operation that drops only duplicate Wan CPU copies
while keeping all loader results intact. Do not delete `sd` or replace parameters
in pinned code: subsequent samplers can depend on them. Any such patch must be
proposed exactly and approved before application.

### Explicit native cache cleanup, only between jobs

If retained RAM is a problem, stop submissions/auto-queue and let **both running
and pending queues empty**. On the pod, from the toolkit, substitute the live
`comfy_pid` from the session memory journal:

```bash
python3 tools/comfy_memory.py --clear-cache --pid COMFY_PID
```

The helper verifies ComfyUI 0.3.46 on IPv4 loopback, checks queue idleness twice,
and sends native `/free` flags `free_memory=true, unload_models=false`. This resets
execution caches without first forcing GPU-managed models into CPU RAM. It never
calls `/interrupt`, clears the queue/history, deletes files, retries a failed
request, restarts a service, or changes pod state. Existing saved videos remain.

**Tradeoff:** clearing execution caches can rerun both Wan loaders and other
nodes. Preserving GPU-managed residency does not guarantee every loader avoids
reload. Use cleanup on demand if measurements justify its time cost; it is not
automatic after every job. `--unload-models` explicitly requests the additional
GPU-model unloading, which can increase CPU pressure and reload work; it is not
the recommended first test.

Before/after memory observations and native request status go to a private,
unique `memory-cleanup-*.jsonl` under `$COMFY_LOG_DIR` (default
`/workspace/wan-cloud-logs`). The native API acknowledges scheduling, not completion.
The helper observes five seconds by default, without claiming cleanup completed.
Inspect RAM and the main session journal before submitting again. Increase
`--observe-seconds` up to 60 for a slow cleanup. All other clients must refrain
from submission: a queue check cannot atomically reserve the native server. A
detected concurrent job results in an explicit uncertainty error, never an interrupt.

### Controlled ComfyUI restart fallback

A restart is **not established as necessary**. If queue-idle native cache reset
does not release sufficient anonymous RAM, or repeat jobs continue to retain
more memory, a fresh ComfyUI process is a separately approved fallback. This
releases process-owned allocations but pays model-load time again and cannot fix
a single job whose peak exceeds the machine's capacity.

With no running/pending jobs and logs/output saved, attach to the existing named
ComfyUI tmux session, stop its foreground `start.sh` with Ctrl-C, confirm that its
owned ComfyUI process exited, and run `./start.sh --full` again in that session.
Do not use `killall`, kill an occupied listener, or restart/terminate the RunPod
pod. Confirm API/node readiness and reconnect using the existing helper if needed.
Do not automate restart after an OOM or silently interrupt any job.

## Essential measurements using the existing recorder

For an authorized service start in named tmux, after normal repository preflight:

```bash
export COMFY_DIR=/workspace/ComfyUI
export COMFY_PORT=8888
export COMFY_PERFORMANCE_INTERVAL=0.5
export COMFY_MEMORY_INTERVAL=0.25
./start.sh --full
```

Startup performs lightweight runtime and readiness checks. Existing generation-authorization/integrity checks still apply.

The existing companion monitor now records startup and idle periods as well as
jobs in `performance/comfy-start-*.log.memory.jsonl`. It records process RSS,
anonymous/file-backed RAM, high-water mark, swap, host used/available RAM, and the
target process's visible memory cgroup limits/current/peak/OOM events. Ancestor
limits are checked; unavailable counters are marked, never guessed. GPU, queue,
and prompt-history queries run off the RAM sampling thread. Kernel peaks are
lifetime counters, not isolated per-job peaks; sampling and disk operations can still miss
spikes. Inspect timestamps and `max_memory_sample_gap_seconds`. GPU readings are
device-wide samples; wrapper Torch peaks in the console do not include every
CuPy/driver allocation.

Per-job `report.json`/Markdown now summarize RAM observations and event changes.
Journals can be summarized offline without touching the original logs:

```bash
python3 tools/memory_diagnostics.py summarize /path/to/SESSION.memory.jsonl
python3 tools/performance.py compare /path/to/performance --limit 4
```

Keep private startup/monitor logs, raw journals and videos together on the verified
network mount. Anonymous RAM, mapped file pages, and total container usage mean
different things. RAM totals do not count unique model tensors or prove a leak;
model identities/residency must be correlated with headers and existing stage logs.
No in-process Wan hook or third-party source patch has been installed.

## Small, controlled GPU test

1. Operator chooses and launches the A6000 48GB / 50GB RAM pod with the existing
   new volume. Supply current SSH host/port/user/key path and explicitly authorize
   inspection/startup and a bounded set of jobs. No pod action is delegated.
2. Verify mount identity, space/inodes, GPU/driver, actual container limit, other
   processes, remote Git status, model integrity and pinned installation. Inspect
   surviving logs before making new measurements. Read model headers; use the
   same image, dimensions, duration and prompts throughout. The saved graph's
   720-pixel short-side rule can produce very large frames for panoramic inputs.
3. Start the recorder/service above and retain at least 30 seconds of idle data.
   First run **one 12-block job**, since one such job previously completed.
   The old 29 GiB observation is not used as its peak. Stop after any OOM or
   failed generation; do not retry or restart automatically.
4. Inspect that job's full RAM/VRAM timeline, HIGH/LOW loading/offloading logs,
   timing and output. Before an 8-block job, require measured 12-block peak plus
   the header-informed weight delta and at least 4 GiB GPU reserve to fit the
   actual device. Require at least 8 GiB visible container headroom before any
   new job. These are conservative admission heuristics, not guarantees. Stop
   dependent testing on OOM-counter increases, missing essential measurements,
   or inadequate headroom; never cap RAM artificially to reproduce a crash.
5. Measure queue-idle native cleanup once if RAM retention needs it, or to put
   the next profile on a fresh execution cache. Record the released RAM and
   cleanup delay. Do not silently treat a cleaned run as a warm-cache run.
6. Run **two consecutive 8-block jobs** if the admission checks pass, retaining
   30 seconds of idle data after each. Do not clean between them unless RAM
   requires it; if cleanup is used, label the result as stability *with cleanup*
   and include its reload time. This initial sequence is at most three jobs.
7. Only if separately authorized and still useful, run a second 12-block job
   for a matched two-job comparison, using the same cleanup policy. Do not pay
   to reproduce a known unsafe second job. A third 8-block job is an optional
   later acceptance check, not automatic extra work.
8. Compare per-job peak/current/retained RAM, file versus anonymous memory,
   OOM-event changes, GPU peaks, stage times, cleanup/reload overhead and valid
   saved videos. Any OOM ends the session's tests. Report whether 8 helps and
   whether queue-idle cleanup is required. No configuration is declared stable
   from local tests, a single generation, or a larger-memory machine.

The operator decides the paid time limit and when to terminate the pod. Stopping
tests, the browser, tunnel, or ComfyUI does not stop GPU rental billing.
