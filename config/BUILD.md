# Introduction

This repository contains a Dockerfile and supporting tools to build the WSL GUI system distro image.

## Quick start

For self-hosting WSLG check use this instructions https://github.com/microsoft/wslg/wiki#installing-self-hosting

## Setup and build WSLG and System Distro

0. Install and start Docker in a Linux or WSL2 environment.

1. Clone the FreeRDP ,Weston and PulseAudio side by side this repo repositories and checkout the "working" branch from each:

    ```bash
    git clone https://github.com/microsoft/FreeRDP-mirror vendor/FreeRDP -b working

    git clone https://github.com/microsoft/weston-mirror.git vendor/weston -b working

    git clone https://github.com/microsoft/pulseaudio-mirror.git vendor/pulseaudio -b working
    ```

2. Fetch the pinned Mesa and DirectX sources.

    ```bash
    git clone --depth 1 -b mesa-26.3.3 https://gitlab.freedesktop.org/mesa/mesa.git vendor/mesa
    git clone --depth 1 -b v1.621.0 https://github.com/microsoft/DirectX-Headers.git vendor/DirectX-Headers-1.0
    ```

3. From the repository root, use Docker with BuildKit and Python 3 and Go 1.26.8 or newer to build one of the x64 system images.

    ```bash
    ./build-and-export.sh                        # Azure Linux 3, system_x64.vhd
    AZURE_LINUX_MAJOR=4 ./build-and-export.sh    # Azure Linux 4, system_x64_azl4.vhd
    ```

4. Follow the [Azure Linux 4 test and rollback instructions](../CONTRIBUTING.md#testing-azure-linux-4) or the [general installation instructions](../CONTRIBUTING.md#installing-a-private-version-of-the-wslg-system-distro).
