"""Read Linux memory counters and safetensors headers without loading model weights."""
import argparse
import json
from pathlib import Path, PurePosixPath
import re
import struct


def integers(path):
    return {parts[0].rstrip(':'): int(parts[1])
            for line in path.read_text().splitlines()
            if len(parts := line.split()) >= 2 and parts[1].isdigit()}


def number(path):
    value = path.read_text().strip()
    return None if value == 'max' else int(value)


def mount_path(value):
    return re.sub(r'\\([0-7]{3})', lambda m: chr(int(m[1], 8)), value)


def cgroup_memory(pid, proc=Path('/proc')):
    """Use the target process's membership/mounts; never assume the host RAM limit.

    Only visible ancestors can be inspected. A namespace can hide stricter limits;
    missing/inaccessible counters are explicit, never interpreted as zero usage.
    """
    result = {'status': 'unavailable', 'levels': [],
              'scope': 'target process and visible cgroup ancestors only'}
    try:
        memberships = [line.split(':', 2) for line in (proc / str(pid) / 'cgroup').read_text().splitlines()]
        mounts = (proc / str(pid) / 'mountinfo').read_text().splitlines()
        selected = None
        for version in (2, 1):
            for line in mounts:
                before, after = line.split(' - ', 1)
                fields, fs = before.split(), after.split()
                if fs[0] != ('cgroup2' if version == 2 else 'cgroup'):
                    continue
                for _, controllers, group in memberships:
                    if version == 2 and controllers != '':
                        continue
                    if version == 1 and ('memory' not in controllers.split(',') or 'memory' not in fs[2].split(',')):
                        continue
                    group, root = PurePosixPath(group), PurePosixPath(mount_path(fields[3]))
                    if '..' in group.parts or not group.is_absolute():
                        continue
                    # A cgroup namespace can report its root as '/', while the
                    # controller mount retains the host subtree as its root.
                    if group == PurePosixPath('/'):
                        relative = PurePosixPath('.')
                    elif group.is_relative_to(root):
                        relative = group.relative_to(root)
                    else:
                        continue
                    mount = Path(mount_path(fields[4]))
                    selected = version, mount / str(relative), mount
                    break
                if selected:
                    break
            if selected:
                break
        if selected is None:
            result['reason'] = 'memory-controller mount/membership not resolved'
            return result
        version, current, mount = selected
        result['version'] = version
        for _ in range(64):
            level = {'path': str(current)}
            try:
                if version == 2:
                    for key, filename in (('current_bytes', 'memory.current'), ('limit_bytes', 'memory.max'),
                                          ('peak_bytes', 'memory.peak'), ('swap_bytes', 'memory.swap.current')):
                        try:
                            level[key] = number(current / filename)
                        except (OSError, ValueError):
                            level[key] = None
                    for key, filename in (('events', 'memory.events'), ('stat', 'memory.stat')):
                        try:
                            values = integers(current / filename)
                            allowed = {'oom', 'oom_kill', 'oom_group_kill', 'max', 'high'} if key == 'events' else {'anon', 'file', 'file_mapped', 'shmem', 'kernel'}
                            level[key] = {k: v for k, v in values.items() if k in allowed}
                        except (OSError, ValueError):
                            level[key] = None
                else:
                    for key, filename in (('current_bytes', 'memory.usage_in_bytes'), ('limit_bytes', 'memory.limit_in_bytes'),
                                          ('peak_bytes', 'memory.max_usage_in_bytes'), ('failcnt', 'memory.failcnt')):
                        try:
                            level[key] = number(current / filename)
                        except (OSError, ValueError):
                            level[key] = None
                    # v1 uses very large sentinels for an unlimited memory limit.
                    if level.get('limit_bytes') is not None and level['limit_bytes'] >= 2 ** 60:
                        level['limit_bytes'] = None
                    try:
                        values = integers(current / 'memory.stat')
                        level['stat'] = {k: v for k, v in values.items() if k in {'rss', 'cache', 'mapped_file', 'swap'}}
                        level['events'] = integers(current / 'memory.oom_control')
                    except (OSError, ValueError):
                        level['stat'] = level['events'] = None
                result['levels'].append(level)
            except OSError:
                result['levels'].append({'path': str(current), 'status': 'unavailable'})
            if current == mount:
                break
            current = current.parent
        limits = [v['limit_bytes'] for v in result['levels'] if v.get('limit_bytes') is not None]
        headroom = [max(0, v['limit_bytes'] - v['current_bytes']) for v in result['levels']
                    if v.get('limit_bytes') is not None and v.get('current_bytes') is not None]
        result['effective_limit_bytes'] = min(limits) if limits else None
        result['headroom_bytes'] = min(headroom) if headroom else None
        result['status'] = 'observed' if any(v.get('current_bytes') is not None for v in result['levels']) else 'unavailable'
    except (OSError, ValueError, IndexError):
        result['reason'] = 'membership, mount, or memory counters unavailable'
    return result


def memory_sample(pid, proc=Path('/proc')):
    result = {'comfy_pid': pid}
    try:
        mem = integers(proc / 'meminfo')
        result['ram_available_kib'] = mem['MemAvailable']
        result['ram_used_kib'] = mem['MemTotal'] - mem['MemAvailable']
        if 'SwapTotal' in mem and 'SwapFree' in mem:
            result['host_swap_used_kib'] = mem['SwapTotal'] - mem['SwapFree']
    except (OSError, ValueError, KeyError):
        result['host_memory_status'] = 'unavailable'
    try:
        values = integers(proc / str(pid) / 'status')
        for field, key in (('VmRSS', 'comfy_rss_kib'), ('VmHWM', 'comfy_hwm_kib'), ('RssAnon', 'comfy_anon_kib'),
                           ('RssFile', 'comfy_file_kib'), ('VmSwap', 'comfy_swap_kib')):
            if field in values:
                result[key] = values[field]
    except (OSError, ValueError):
        result['process_memory_status'] = 'unavailable'
    result['container_memory'] = cgroup_memory(pid, proc)
    return result


def summarize_samples(path):
    """Streaming summary, also usable on an idle/session journal after a crash."""
    result = {'samples': 0, 'cgroups': {},
              'limits': 'Sampled peaks can miss spikes; kernel peaks cover cgroup lifetime, not just this job. RAM is not a model-tensor inventory.'}
    previous_memory_time = None
    if not Path(path).exists():
        return result
    with Path(path).open() as stream:
        for line in stream:
            try:
                value = json.loads(line)
            except ValueError:
                result['truncated_or_invalid_lines'] = result.get('truncated_or_invalid_lines', 0) + 1
                continue
            result['samples'] += 1
            if value.get('kind') == 'memory' and isinstance(value.get('monotonic'), (int, float)):
                if previous_memory_time is not None:
                    result['max_memory_sample_gap_seconds'] = max(result.get('max_memory_sample_gap_seconds', 0), value['monotonic'] - previous_memory_time)
                previous_memory_time = value['monotonic']
            for source, key, operation in (('comfy_rss_kib', 'max_comfy_rss_kib', max),
                                           ('comfy_anon_kib', 'max_comfy_anon_kib', max),
                                           ('ram_available_kib', 'min_host_available_kib', min)):
                if isinstance(value.get(source), (int, float)):
                    result[key] = operation(result.get(key, value[source]), value[source])
            container = value.get('container_memory', {})
            if container.get('headroom_bytes') is not None:
                h = container['headroom_bytes']
                result['min_container_headroom_bytes'] = min(result.get('min_container_headroom_bytes', h), h)
            for level in container.get('levels', []):
                item = result['cgroups'].setdefault(level['path'], {})
                for source, target in (('current_bytes', 'sampled_peak_bytes'), ('peak_bytes', 'kernel_lifetime_peak_bytes')):
                    if level.get(source) is not None:
                        item[target] = max(item.get(target, 0), level[source])
                events = level.get('events')
                if events is not None:
                    item.setdefault('first_events', events)
                    item['last_events'] = events
                    item['event_changes'] = {k: v - item['first_events'][k] for k, v in events.items() if k in item['first_events']}
    return result


def model_header(path):
    """Read only the bounded JSON header, never tensor bodies or Torch modules."""
    path = Path(path)
    size = path.stat().st_size
    with path.open('rb') as stream:
        prefix = stream.read(8)
        if len(prefix) != 8:
            raise ValueError('Truncated safetensors header')
        length = struct.unpack('<Q', prefix)[0]
        if not 2 <= length <= min(16 * 1024 * 1024, size - 8):
            raise ValueError('Invalid or oversized safetensors header')
        header = json.loads(stream.read(length))
    if not isinstance(header, dict):
        raise ValueError('Safetensors header must be an object')
    blocks, dtypes = {}, {}
    for name, value in header.items():
        if name == '__metadata__':
            continue
        start, end = value['data_offsets']
        if not isinstance(start, int) or not isinstance(end, int) or not 0 <= start <= end <= size - length - 8:
            raise ValueError('Invalid tensor offsets')
        count = end - start
        dtypes[value['dtype']] = dtypes.get(value['dtype'], 0) + count
        match = re.search(r'(?:^|\.)blocks\.(\d+)\.', name)
        if match:
            key = int(match[1])
            blocks[key] = blocks.get(key, 0) + count
    result = {'file': path.name, 'storage_bytes_by_dtype': dtypes, 'block_count': len(blocks),
              'block_storage_bytes': blocks, 'evidence': 'stored tensor bytes from header; not runtime allocation or checksum validation'}
    result['architecture_shapes'] = {name: value.get('shape') for name, value in header.items()
                                     if name.endswith(('blocks.0.self_attn.q.weight', 'blocks.0.ffn.0.weight', 'blocks.0.cross_attn.k_img.weight'))}
    if set(blocks) == set(range(40)):
        result['12_to_8_stored_weight_delta_bytes'] = {
            'initial_placement_or_patched_path': sum(blocks[i] for i in range(28, 32)),
            'ordinary_sampler_minus_one_path': sum(blocks[i] for i in range(29, 33))}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    headers = commands.add_parser('headers', help='inspect installed model headers without loading weights')
    headers.add_argument('models', nargs='+')
    summary = commands.add_parser('summarize', help='summarize a job or session memory journal offline')
    summary.add_argument('journal')
    args = parser.parse_args()
    value = [model_header(p) for p in args.models] if args.command == 'headers' else summarize_samples(args.journal)
    print(json.dumps(value, indent=2))


if __name__ == '__main__':
    main()
