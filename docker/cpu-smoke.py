"""Start the actual packaged ComfyUI on CPU and exercise the browser proxy."""
import base64
import json
import os
import secrets
import subprocess
import time
import urllib.error
import urllib.request

import pod


def fetch(path, auth=None):
    headers = {"Authorization": auth} if auth else {}
    request = urllib.request.Request("http://127.0.0.1:8888" + path, headers=headers)
    return urllib.request.urlopen(request, timeout=3)


def expect(path, code, auth=None):
    try:
        with fetch(path, auth) as response:
            assert response.status == code, response.status
    except urllib.error.HTTPError as error:
        assert error.code == code, error.code


def main():
    os.umask(0o077)
    password = secrets.token_urlsafe(32)
    os.environ["WAN_BROWSER_PASSWORD"] = password
    pod.proxy_password()
    auth = "Basic " + base64.b64encode(("wan:" + password).encode()).decode()
    pod.runtime_paths()
    ready = pod.STATE / "ready"
    log = pod.STATE / "cpu-smoke.log"
    with (subprocess.Popen(["nginx", "-c", str(pod.TOOLS / "docker/nginx.conf"), "-g", "daemon off;"]) as nginx,
          log.open("wb") as output):
        try:
            for _ in range(30):
                try:
                    expect("/", 503, auth)
                    break
                except urllib.error.URLError:
                    assert nginx.poll() is None
                    time.sleep(0.1)
            else:
                raise RuntimeError("Proxy did not bind")
            with subprocess.Popen(pod.app_command("--cpu"), cwd=pod.COMFY, stdout=output, stderr=subprocess.STDOUT) as app:
                try:
                    for _ in range(120):
                        if app.poll() is not None:
                            raise RuntimeError(f"ComfyUI exited with {app.returncode}")
                        try:
                            pod.health(8188, pod.WORKFLOW)
                        except (OSError, RuntimeError) as error:
                            last = error
                            time.sleep(1)
                        else:
                            break
                    else:
                        raise RuntimeError(f"CPU ComfyUI readiness failed: {last}")
                    with log.open(errors="replace") as startup:
                        for line in startup:
                            assert pod.import_failure(line) is None, line
                    ready.touch()
                    expect("/", 401)
                    expect("/object_info", 401, "Basic d2FuOndyb25n")
                    with fetch("/", auth) as response:
                        assert b"<html" in response.read().lower()
                    with fetch("/system_stats", auth) as response:
                        assert "system" in json.load(response)
                    with fetch("/object_info", auth) as response:
                        from comfy_health import required_nodes
                        assert required_nodes(pod.WORKFLOW) <= json.load(response).keys()
                    from websocket import create_connection
                    with_socket = create_connection("ws://127.0.0.1:8888/ws?clientId=cpu-smoke",
                                                    header={"Authorization": auth}, timeout=5)
                    try:
                        assert json.loads(with_socket.recv())["type"] == "status"
                    finally:
                        with_socket.close()
                finally:
                    app.terminate()
                    app.wait(timeout=15)
        finally:
            nginx.terminate()
    print("Packaged CPU ComfyUI, workflow nodes, readiness gate, browser auth and WebSocket passed")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log = pod.STATE / "cpu-smoke.log"
        if log.is_file():
            print(log.read_text(errors="replace"))
        raise
