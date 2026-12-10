"""Memory/cleanup regressions with synthetic counters and APIs; no GPU or models."""
import contextlib
import io
import json
import os
from pathlib import Path
import stat
import struct
import sys
import tempfile
import socket
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import comfy_memory as cleanup
import memory_diagnostics as memory
import performance as perf

ROOT = Path(__file__).resolve().parents[1]


class LinuxCounters(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.proc = self.root / 'proc'
        (self.proc / '123').mkdir(parents=True)
        self.mount = self.root / 'controller'
        self.group = self.mount / 'slice/job'
        self.group.mkdir(parents=True)
        (self.proc / '123/cgroup').write_text('0::/slice/job\n')
        (self.proc / '123/mountinfo').write_text(f'1 0 0:1 / {self.mount} rw - cgroup2 cgroup rw\n')

    def counters(self, path, current, limit):
        for name, text in {'memory.current': str(current), 'memory.max': str(limit), 'memory.peak': '90',
                           'memory.events': 'oom 0\noom_kill 0\nmax 2\n', 'memory.stat': 'anon 30\nfile 10\nfile_mapped 8\n',
                           'memory.swap.current': '0'}.items():
            (path / name).write_text(text)

    def test_ancestor_limit_and_headroom_override_leaf(self):
        self.counters(self.group, 30, 100)
        self.counters(self.group.parent, 59, 60)
        result = memory.cgroup_memory(123, self.proc)
        self.assertEqual(result['effective_limit_bytes'], 60)
        self.assertEqual(result['headroom_bytes'], 1)
        self.assertEqual(result['levels'][0]['stat']['anon'], 30)
        self.assertEqual(result['levels'][0]['peak_bytes'], 90)
        self.assertEqual(result['levels'][0]['events']['oom_kill'], 0)

    def test_missing_peak_and_unlimited_are_not_zero(self):
        self.counters(self.group, 30, 'max')
        (self.group / 'memory.peak').unlink()
        result = memory.cgroup_memory(123, self.proc)
        self.assertIsNone(result['effective_limit_bytes'])
        self.assertIsNone(result['headroom_bytes'])
        self.assertIsNone(result['levels'][0]['peak_bytes'])
        self.assertEqual(memory.cgroup_memory(999, self.proc)['status'], 'unavailable')

    def test_namespaced_controller_root(self):
        (self.proc / '123/cgroup').write_text('0::/\n')
        (self.proc / '123/mountinfo').write_text(f'1 0 0:1 /host/pod {self.mount} rw - cgroup2 cgroup rw\n')
        self.counters(self.mount, 42, 50)
        result = memory.cgroup_memory(123, self.proc)
        self.assertEqual(result['headroom_bytes'], 8)
        self.assertEqual(len(result['levels']), 1)

    def test_v1_memory_controller_and_process_metrics(self):
        (self.proc / '123/cgroup').write_text('4:memory:/slice/job\n')
        (self.proc / '123/mountinfo').write_text(f'1 0 0:1 / {self.mount} rw - cgroup cgroup rw,memory\n')
        for name, text in {'memory.usage_in_bytes': '30', 'memory.limit_in_bytes': '50',
                           'memory.max_usage_in_bytes': '40', 'memory.failcnt': '1',
                           'memory.stat': 'rss 20\ncache 10\nswap 0\n',
                           'memory.oom_control': 'under_oom 0\noom_kill 1\n'}.items():
            (self.group / name).write_text(text)
        (self.proc / '123/status').write_text('VmRSS: 40 kB\nVmHWM: 60 kB\nRssAnon: 25 kB\nRssFile: 15 kB\nVmSwap: 3 kB\n')
        (self.proc / 'meminfo').write_text('MemTotal: 100 kB\nMemAvailable: 70 kB\nSwapTotal: 10 kB\nSwapFree: 8 kB\n')
        result = memory.memory_sample(123, self.proc)
        self.assertEqual(result['container_memory']['version'], 1)
        self.assertEqual(result['container_memory']['headroom_bytes'], 20)
        self.assertEqual(result['container_memory']['levels'][0]['events']['oom_kill'], 1)
        self.assertEqual(result['comfy_anon_kib'], 25)
        self.assertEqual(result['comfy_hwm_kib'], 60)
        self.assertEqual(result['host_swap_used_kib'], 2)

    def test_session_journal_includes_idle_and_summary_recovers_oom_change(self):
        recorder = perf.Recorder(self.root / 'logs', self.root / 'console', 'fixture')
        for current, oom in ((30, 0), (49, 1)):
            recorder.sampled({'comfy_rss_kib': current, 'container_memory': {'headroom_bytes': 50-current,
                'levels': [{'path': '/fixture', 'current_bytes': current, 'peak_bytes': 50, 'events': {'oom_kill': oom}}]}})
        journal = self.root / 'logs/fixture.memory.jsonl'
        with journal.open('a') as stream:
            stream.write('{partial')
        result = memory.summarize_samples(journal)
        self.assertEqual(result['samples'], 2)
        self.assertEqual(result['max_comfy_rss_kib'], 49)
        self.assertEqual(result['min_container_headroom_bytes'], 1)
        self.assertEqual(result['cgroups']['/fixture']['event_changes']['oom_kill'], 1)
        self.assertEqual(result['truncated_or_invalid_lines'], 1)
        self.assertIsNone(json.loads(journal.read_text().splitlines()[0])['prompt_id'])
        self.assertEqual(stat.S_IMODE(journal.stat().st_mode), 0o600)

    def test_slow_gpu_and_queue_queries_do_not_block_fast_idle_ram_samples(self):
        sender, receiver = socket.socketpair(socket.AF_UNIX, socket.SOCK_DGRAM)
        self.addCleanup(sender.close)
        self.addCleanup(receiver.close)
        args = types.SimpleNamespace(fd=receiver.detach(), root=str(self.root / 'logs'), console=str(self.root / 'console'),
                                     session='slow-queries', directory=None, pid=os.getpid(), port=8888,
                                     interval=1, memory_interval=.1)
        def slow_gpu(*args):
            time.sleep(.8)
            return {'gpus': [], 'monotonic': time.monotonic()}
        def slow_queue(*args):
            time.sleep(.8)
            return {'queue_running': [], 'queue_pending': []}
        errors = []
        def run():
            try:
                perf.monitor(args)
            except Exception as error:
                errors.append(error)
        with patch.object(perf, 'sample', side_effect=slow_gpu), patch.object(perf, 'api_get', side_effect=slow_queue), patch.object(perf, 'memory_sample', return_value={'comfy_rss_kib': 10}):
            thread = threading.Thread(target=run)
            thread.start()
            try:
                time.sleep(1.1)
            finally:
                sender.send(json.dumps({'type': 'shutdown'}).encode())
                thread.join(timeout=3)
        self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        summary = memory.summarize_samples(self.root / 'logs/slow-queries.memory.jsonl')
        self.assertGreaterEqual(summary['samples'], 5)
        self.assertLess(summary['max_memory_sample_gap_seconds'], .6)

    def test_late_gpu_sample_is_not_assigned_to_the_next_job(self):
        recorder = perf.Recorder(self.root / 'logs', self.root / 'console', 'late-gpu')
        recorder.event({'type': 'execution_start', 'prompt_id': 'new', 'monotonic': 10, 'utc': 'fixture'})
        recorder.sampled({'gpus': [{'uuid': 'GPU-fixture', 'memory.used': 40000}], 'observation_prompt_id': 'old'})
        self.assertEqual(recorder.active['sampled_peak_vram_mib'], {})
        rows = (self.root / 'logs/late-gpu.memory.jsonl').read_text().splitlines()
        self.assertEqual(json.loads(rows[0])['prompt_id'], 'old')


class HeadersAndWorkflow(unittest.TestCase):
    def test_bounded_header_reads_tensor_metadata_not_weights(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'fixture.safetensors'
            header = {f'blocks.{i}.self_attn.q.weight': {'dtype': 'F16', 'shape': [2], 'data_offsets': [i*4, i*4+4]} for i in range(40)}
            data = json.dumps(header).encode()
            path.write_bytes(struct.pack('<Q', len(data)) + data + b'\0' * 160)
            result = memory.model_header(path)
            self.assertEqual(result['block_count'], 40)
            self.assertEqual(result['storage_bytes_by_dtype'], {'F16': 160})
            self.assertEqual(set(result['12_to_8_stored_weight_delta_bytes'].values()), {16})
            path.write_bytes(struct.pack('<Q', 2**40) + b'{}')
            with self.assertRaisesRegex(ValueError, 'header'):
                memory.model_header(path)

    def test_experiments_change_only_requested_swap_count(self):
        canonical = json.loads((ROOT / 'workflows/Wan22-I2V-Remix.json').read_text())
        for blocks in (12, 8):
            copy = json.loads((ROOT / f'workflows/Wan22-I2V-Remix-blocks-{blocks}-experimental.json').read_text())
            node = next(n for n in copy['nodes'] if n['id'] == 128)
            self.assertEqual(node['widgets_values'][0], blocks)
            node['widgets_values'][0] = 20
            self.assertEqual(copy, canonical)


class NativeCleanup(unittest.TestCase):
    idle = {'queue_running': [], 'queue_pending': []}
    stats = {'system': {'comfyui_version': '0.3.46'}}

    def test_busy_or_unrecognized_queue_never_posts(self):
        for queue in ({'queue_running': [['job']], 'queue_pending': []}, {'queue_running': [], 'queue_pending': [['job']]}, {}):
            with patch.object(cleanup, 'request_json', return_value=queue) as request:
                with self.assertRaises(RuntimeError):
                    cleanup.require_idle(8888)
                self.assertTrue(all(len(c.args) == 2 for c in request.call_args_list))

    def test_cleanup_preserves_gpu_manager_unless_explicit_and_records_ack_only(self):
        for unload in (False, True):
            with tempfile.TemporaryDirectory() as tmp:
                def api(port, route, payload=None):
                    return self.stats if route == '/system_stats' else self.idle if route == '/queue' else {}
                with patch.object(cleanup, 'request_json', side_effect=api) as request, contextlib.redirect_stdout(io.StringIO()) as output:
                    evidence = cleanup.cleanup(8888, os.getpid(), tmp, .001, unload)
                post = [c for c in request.call_args_list if len(c.args) == 3]
                self.assertEqual(len(post), 1)
                self.assertEqual(post[0].args, (8888, '/free', {'free_memory': True, 'unload_models': unload}))
                rows = [json.loads(line) for line in evidence.read_text().splitlines()]
                ack = next(r for r in rows if r['kind'] == 'acknowledged')
                self.assertEqual(ack['completion'], 'not exposed by native API')
                self.assertIn('no stability claim', output.getvalue())
                self.assertEqual(stat.S_IMODE(evidence.stat().st_mode), 0o600)

    def test_racing_submission_reports_uncertainty_without_interrupt_or_retry(self):
        responses = [self.stats, self.idle, self.idle, {}, {'queue_running': [['new job']], 'queue_pending': []}]
        with tempfile.TemporaryDirectory() as tmp, patch.object(cleanup, 'request_json', side_effect=responses) as request:
            with self.assertRaisesRegex(RuntimeError, 'not confirmed'):
                cleanup.cleanup(8888, os.getpid(), tmp, .001)
            self.assertEqual([c.args[1] for c in request.call_args_list].count('/free'), 1)
            self.assertNotIn('/interrupt', [c.args[1] for c in request.call_args_list])
            self.assertIn('uncertain_or_failed', next(Path(tmp).glob('*.jsonl')).read_text())

    def test_network_failure_is_not_retried(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(cleanup, 'request_json', side_effect=[self.stats, self.idle, self.idle, OSError('timeout')]) as request:
            with self.assertRaisesRegex(RuntimeError, 'not confirmed'):
                cleanup.cleanup(8888, os.getpid(), tmp)
            self.assertEqual(sum(c.args[1] == '/free' for c in request.call_args_list), 1)

    def test_wrong_version_never_cleans(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(cleanup, 'request_json', return_value={'system': {'comfyui_version': 'other'}}) as request:
            with self.assertRaisesRegex(RuntimeError, '0.3.46'):
                cleanup.cleanup(8888, os.getpid(), tmp)
            self.assertEqual(request.call_count, 1)

    def test_http_is_loopback_bounded_and_does_not_follow_redirects(self):
        response = Mock(status=200)
        response.read.return_value = b''
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        opener = Mock()
        opener.open.return_value = response
        with patch.object(cleanup.urllib.request, 'build_opener', return_value=opener) as build:
            self.assertEqual(cleanup.request_json(8888, '/free', {'free_memory': True}), {})
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, 'http://127.0.0.1:8888/free')
            self.assertEqual(request.get_method(), 'POST')
            self.assertEqual(build.call_args.args[0].proxies, {})
            self.assertIsNone(build.call_args.args[1].redirect_request(None))
            response.read.return_value = b'x' * (2 * 1024 * 1024 + 1)
            with self.assertRaisesRegex(RuntimeError, 'limit'):
                cleanup.request_json(8888, '/queue')


if __name__ == '__main__':
    unittest.main()
