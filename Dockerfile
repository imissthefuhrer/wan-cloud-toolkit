FROM nvidia/cuda:12.4.1-devel-ubuntu22.04@sha256:5645fec64549cc35930eee9d85aafd2b0006c0c3f22632be5a1d85e2604e9749
ENV DEBIAN_FRONTEND=noninteractive PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 HF_HOME=/var/lib/wan/cache/huggingface \
    XDG_CACHE_HOME=/var/lib/wan/cache TORCH_HOME=/var/lib/wan/cache/torch
RUN apt-get update && apt-get install -y --no-install-recommends \
    ca-certificates curl wget git python3 build-essential pkg-config ffmpeg \
    libgl1 libglib2.0-0 nginx apache2-utils util-linux openssh-server && rm -f /etc/ssh/ssh_host_* && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/wan/toolkit
COPY . .
RUN install/python.sh --image-build && install/comfyui.sh --image-build && \
    install/nodes.sh --image-build && rm -rf /opt/wan/wan-cache
EXPOSE 8888 22
ENTRYPOINT ["/opt/wan/ComfyUI/venv/bin/python", "/opt/wan/toolkit/docker/pod.py"]
