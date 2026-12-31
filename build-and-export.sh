#!/bin/bash
# `-o pipefail` so an in-pipeline `git describe` failure isn't masked by a
# later cat/echo. `-u` is deliberately omitted: a few vendor-version vars
# are intentionally derived with fall-through defaults below.
set -eo pipefail

case "${TARGET_ARCH:-$(uname -m)}" in
    x64|amd64|x86_64) arch=x64; machine=x86_64; platform=linux/amd64 ;;
    arm64|aarch64) arch=arm64; machine=aarch64; platform=linux/arm64 ;;
    *) echo "Unsupported target architecture" >&2; exit 2 ;;
esac
major=${AZURE_LINUX_MAJOR-3}
case "$major" in
    3) image="system-distro-$arch"; output="system_$arch" ;;
    4) image="system-distro-$arch-azl4"; output="system_${arch}_azl4" ;;
    *) echo "AZURE_LINUX_MAJOR must be 3 or 4" >&2; exit 2 ;;
esac

case "${1:-}" in
    --export) ;;
    --prepare|"") ;;
    *) echo "Usage: $0 [--prepare|--export]" >&2; exit 2 ;;
esac

if [[ ${1:-} != --export ]]; then
    # Local dev build: derive a clean NuGet-style version plus the full
    # commit SHA for the wslg repo, plus version identifiers for each
    # vendor component, all of which the Dockerfile bakes into
    # /etc/versions.txt. CI uses the same get-nuget-version.sh helper with
    # a branch-derived separator (see wslg-build's pipeline-shared.yml).
    #
    # `|| true` lets shallow/tag-less local checkouts still build (falling
    # back to "dev"). Stderr is intentionally NOT silenced so the real
    # reason for a fallback (e.g. "make sure tags are available") is visible.
    WSLG_VERSION=$(./devops/get-nuget-version.sh "-Beta" || true)
    WSLG_VERSION=${WSLG_VERSION:-dev}
    # Use the literal "dev" sentinel (not "unknown") for the git-failure fallback
    # so the Dockerfile's fail-fast can keep rejecting the truly-suspicious
    # "unknown"/"<unknown>" cases that only ever appear when CI forgets a
    # --build-arg, while still letting a tarball-sourced local-dev checkout
    # build successfully.
    WSLG_COMMIT=$(git rev-parse HEAD 2>/dev/null || echo "dev")

    # Vendor components: use rev-parse for the git-sourced ones, fall back
    # to the "dev" sentinel if a vendor dir was sourced from a tarball locally.
    vendor_commit() { git -C "$1" rev-parse HEAD 2>/dev/null || echo "dev"; }
    DIRECTX_HEADERS_VERSION=$(vendor_commit vendor/DirectX-Headers-1.0)
    FREERDP_COMMIT=$(vendor_commit vendor/FreeRDP)
    MESA_VERSION=$(vendor_commit vendor/mesa)
    PULSEAUDIO_COMMIT=$(vendor_commit vendor/pulseaudio)
    WESTON_COMMIT=$(vendor_commit vendor/weston)

    # CI and local builds must pass identical metadata to the Dockerfile.
    args=(
        "AZURE_LINUX_MAJOR=$major"
        "WSLG_VERSION=$WSLG_VERSION"
        "WSLG_COMMIT=$WSLG_COMMIT"
        "WSLG_ARCH=$machine"
        "DIRECTX_HEADERS_VERSION=$DIRECTX_HEADERS_VERSION"
        "FREERDP_COMMIT=$FREERDP_COMMIT"
        "MESA_VERSION=$MESA_VERSION"
        "PULSEAUDIO_COMMIT=$PULSEAUDIO_COMMIT"
        "WESTON_COMMIT=$WESTON_COMMIT"
    )
    if [[ ${1:-} == --prepare ]]; then
        {
            echo "image=$image"
            echo 'args<<END_ARGS'
            printf '%s\n' "${args[@]}"
            echo 'END_ARGS'
        } >> "${GITHUB_OUTPUT:?}"
        exit 0
    fi
    flags=()
    for arg in "${args[@]}"; do flags+=(--build-arg "$arg"); done
    DOCKER_BUILDKIT=1 docker build --pull --platform "$platform" -f Dockerfile -t "$image" "${flags[@]}" .
fi

echo ""
echo "=== Exporting Docker container to tar ==="
container=$(docker create --platform "$platform" "$image")
trap 'docker rm "$container" >/dev/null' EXIT
docker export "$container" > "$output.tar"

echo ""
echo "=== Converting tar to VHD ==="
./devops/tar2ext4.sh "$output.tar" "$output.vhd"
echo ""
echo "=== Done! ==="
echo "Output file: $(pwd)/$output.vhd"
ls -lh "$output.vhd"
