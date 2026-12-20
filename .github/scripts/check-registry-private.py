"""Fail the release if GHCR allows an anonymous pull of the image."""
import json
import sys
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


def main(ref):
    repo, digest = ref.removeprefix("ghcr.io/").split("@")
    params = urlencode({"service": "ghcr.io", "scope": f"repository:{repo}:pull"})
    try:
        with urlopen(f"https://ghcr.io/token?{params}", timeout=20) as response:
            token = json.load(response)["token"]
        headers = {"Authorization": "Bearer " + token,
                   "Accept": "application/vnd.docker.distribution.manifest.v2+json"}
        with urlopen(Request(f"https://ghcr.io/v2/{repo}/manifests/{digest}", headers=headers), timeout=20):
            raise SystemExit("GHCR permits anonymous pulls of this release")
    except HTTPError as error:
        if error.code not in {401, 403}:
            raise
    print("Verified that GHCR blocks anonymous pulls")


if __name__ == "__main__":
    main(sys.argv[1])
