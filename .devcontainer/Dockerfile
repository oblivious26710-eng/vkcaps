FROM mcr.microsoft.com/devcontainers/base:ubuntu-24.04

RUN apt-get update && export DEBIAN_FRONTEND=noninteractive \
    && apt-get install -y --no-install-recommends \
       build-essential cmake ninja-build git curl unzip zip xz-utils \
       python3 python3-pip pkg-config mingw-w64 \
    && rm -rf /var/lib/apt/lists/*
