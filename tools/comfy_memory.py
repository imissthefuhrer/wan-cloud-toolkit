"""Explicit, queue-idle native ComfyUI cache cleanup; never interrupt or restart jobs."""
import argparse
import json
import os
from pathlib import Path
import tempfile
import time
import urllib.request

from comfy_health import port_number
from memory_diagnostics import memory_sample
from performance import private_append, stamp


def request_json(port, route, payload=None):
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(f'http://127.0.0.1:{port_number(port)}{route}', data=data,
                                     headers={'Content-Type': 'application/json'})
    with opener.open(request, timeout=2) as response:
        if response.status != 200:
            raise RuntimeError('ComfyUI did not acknowledge the request')
        raw = response.read(2 * 1024 * 1024 + 1)
        if len(raw) > 2 * 1024 * 1024:
            raise RuntimeError('ComfyUI response exceeds safety limit')
    return json.loads(raw) if raw else {}


def require_idle(port):
    queue = request_json(port, '/queue')
    if not isinstance(queue, dict) or any(not isinstance(queue.get(k), list) for k in ('queue_running', 'queue_pending')):
        raise RuntimeError('Queue response is invalid; no cleanup authorized')
    if queue['queue_running'] or queue['queue_pending']:
        raise RuntimeError('Queue is busy: stop submitting and wait for running/pending jobs; no job was interrupted')


def cleanup(port, pid, log_dir, observe_seconds=5, unload_models=False):
    if pid <= 0 or not Path(f'/proc/{pid}/status').is_file():
        raise ValueError('Supply the live ComfyUI PID from the session memory journal')
    stats = request_json(port, '/system_stats')
    system = stats.get('system') if isinstance(stats, dict) else None
    if not isinstance(system, dict) or system.get('comfyui_version') != '0.3.46':
        raise RuntimeError('Expected ComfyUI 0.3.46; refusing an unverified cleanup target')
    require_idle(port)
    directory = Path(log_dir)
    directory.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='memory-cleanup-', suffix='.jsonl', dir=directory)
    os.close(fd)
    evidence = Path(name)

    def record(kind, **extra):
        private_append(evidence, json.dumps({'utc': stamp(), 'monotonic': time.monotonic(), 'kind': kind,
                                           **memory_sample(pid), **extra}) + '\n')

    record('before')
    # No other browser/API client should submit during this operation. The native
    # endpoint schedules flags at a worker boundary; it cannot atomically reserve idle.
    require_idle(port)
    payload = {'free_memory': True, 'unload_models': unload_models}
    try:
        record('request', native_flags=payload)
        request_json(port, '/free', payload)
        record('acknowledged', completion='not exposed by native API')
        deadline = time.monotonic() + observe_seconds
        while True:
            require_idle(port)
            record('observation')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            time.sleep(min(.25, remaining))
    except Exception as error:
        record('uncertain_or_failed', error_type=type(error).__name__,
               detail='No automatic retry or interruption. Native flags may already be pending/applied.')
        raise RuntimeError(f'Cleanup not confirmed; inspect {evidence}. No retry or job interruption was attempted.') from error
    print(f'Native cache-reset request acknowledged; observations: {evidence}')
    print('Completion has no API acknowledgement. Compare memory and logs before another job; no stability claim is made.')
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--clear-cache', action='store_true', help='explicitly discard execution caches; loader nodes may rerun')
    parser.add_argument('--unload-models', action='store_true', help='also unload GPU-managed models (can increase CPU RAM and reload work)')
    parser.add_argument('--pid', required=True, type=int)
    parser.add_argument('--port', type=port_number, default=8888)
    parser.add_argument('--observe-seconds', type=float, default=5)
    parser.add_argument('--log-dir', default=os.environ.get('COMFY_LOG_DIR', '/workspace/wan-cloud-logs'))
    args = parser.parse_args()
    if not args.clear_cache:
        parser.error('--clear-cache is required; cleanup is never automatic')
    if not 0 < args.observe_seconds <= 60:
        parser.error('--observe-seconds must be greater than zero and at most 60')
    try:
        cleanup(args.port, args.pid, args.log_dir, args.observe_seconds, args.unload_models)
    except (OSError, ValueError, RuntimeError) as error:
        parser.exit(1, f'{error}\n')


if __name__ == '__main__':
    main()
