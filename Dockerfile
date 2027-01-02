# BuildKit selects matching compiler and runtime stages. Keep the original
# MARINER_IMAGE override for existing Azure Linux 3 builds.
ARG AZURE_LINUX_MAJOR=3
ARG AZURE_LINUX_4_IMAGE=mcr.microsoft.com/azurelinux/core:4
ARG MARINER_IMAGE=mcr.microsoft.com/azurelinux/base/core:3.0

# Create a builder image with the compilers, etc. needed
FROM ${MARINER_IMAGE} AS build-env-3

# Install all the required packages for building. This list is probably
# longer than necessary.
RUN echo "== Install Git/CA certificates ==" && \
    tdnf update -y && \
    tdnf install -y \
        git \
        ca-certificates

RUN echo "== Install Core dependencies ==" && \
    tdnf install -y \
        alsa-lib \
        alsa-lib-devel  \
        autoconf  \
        automake  \
        binutils  \
        bison  \
        build-essential  \
        cairo \
        cairo-devel \
        clang  \
        clang-devel  \
        cmake  \
        dbus  \
        dbus-devel  \
        dbus-glib  \
        dbus-glib-devel  \
        diffutils  \
        elfutils-devel  \
        file-libs  \
        flex  \
        fontconfig-devel  \
        gawk  \
        gcc  \
        gettext  \
        glibc-devel  \
        glib-schemas \
        gobject-introspection  \
        gobject-introspection-devel  \
        harfbuzz  \
        harfbuzz-devel  \
        kernel-headers  \
        intltool \
        libatomic_ops  \
        libcap-devel  \
        libffi  \
        libffi-devel  \
        libgudev  \
        libgudev-devel  \
        libjpeg-turbo  \
        libjpeg-turbo-devel  \
        libltdl  \
        libltdl-devel  \
        libpng-devel  \
        librsvg2-devel \
        libtiff  \
        libtiff-devel  \
        libusb  \
        libusb-devel  \
        libwebp  \
        libwebp-devel  \
        libxml2 \
        libxml2-devel  \
        make  \
        meson  \
        newt  \
        nss  \
        nss-libs  \
        openldap  \
        openssl-devel  \
        pam-devel  \
        pango  \
        pango-devel  \
        patch  \
        perl-XML-Parser \
        polkit-devel  \
        python3-devel \
        python3-mako  \
        python3-markupsafe \
        sed \
        sqlite-devel \
        systemd-devel  \
        tar \
        unzip  \
        vala  \
        vala-devel  \
        vala-tools  \
        zlib-devel

RUN echo "== Install UI dependencies ==" && \
    tdnf    install -y \
            libdrm-devel \
            libepoxy-devel \
            libevdev \
            libevdev-devel \
            libinput \
            libinput-devel \
            libpciaccess-devel \
            libSM-devel \
            libsndfile \
            libsndfile-devel \
            libXcursor \
            libXcursor-devel \
            libXdamage-devel \
            libXfont2-devel \
            libXi \
            libXi-devel \
            libxkbcommon-devel \
            libxkbfile-devel \
            libXrandr-devel \
            libxshmfence-devel \
            libXtst \
            libXtst-devel \
            libXxf86vm-devel \
            wayland-devel \
            wayland-protocols-devel \
            xkbcomp \
            xkeyboard-config \
            xorg-x11-server-Xwayland-devel \
            xorg-x11-util-macros

# Mesa 26 requires Meson >= 1.5. Keep the newer tooling in the builder.
RUN tdnf install -y python3-pip && \
    python3 -m pip install --no-cache-dir --target=/opt/mesa-tools \
        meson==1.13.1 PyYAML==6.0.5 packaging==26.4
ENV PYTHONPATH=/opt/mesa-tools

# Azure Linux 4 splits development files and uses DNF5. Keep builddeps out
# of the final image. All WSLg components are built against the selected OS.
FROM ${AZURE_LINUX_4_IMAGE} AS build-env-4
COPY config/azurelinux4-builddeps.repo /etc/yum.repos.d/
RUN . /etc/os-release && test "$ID:${VERSION_ID%%.*}" = azurelinux:4 && \
    dnf5 -y --setopt=install_weak_deps=False upgrade && \
    dnf5 -y --setopt=install_weak_deps=False install \
        alsa-lib-devel binutils bison ca-certificates cairo-devel clang cmake \
        dbus-devel dbus-glib-devel diffutils elfutils-devel expat-devel \
        findutils flex fontconfig-devel freetype-devel gawk gcc gcc-c++ \
        gettext git glib2-devel gzip libatomic_ops-devel libcap-devel \
        libdrm-devel libepoxy-devel libevdev-devel libffi-devel libglvnd-devel \
        libgudev-devel libicu-devel libinput-devel libjpeg-turbo-devel \
        libpciaccess-devel libpng-devel librsvg2-devel libsndfile-devel \
        libtool-ltdl-devel libusb1-devel libwebp-devel libxkbcommon-devel \
        libxml2-devel libxcb-devel libICE-devel libSM-devel libX11-devel \
        libXcursor-devel libXdamage-devel libXext-devel libXfixes-devel \
        libXi-devel libXrandr-devel libXrender-devel libxshmfence-devel \
        libXtst-devel libXxf86vm-devel make meson nasm ninja-build \
        openssl-devel pam-devel pango-devel patch perl-XML-Parser \
        pixman-devel pkgconf-pkg-config python3-devel python3-mako \
        python3-packaging python3-pyyaml python3-setuptools sed sqlite-devel \
        systemd-devel tar wayland-devel wayland-protocols-devel which \
        xkeyboard-config xorg-x11-proto-devel xorg-x11-server-Xwayland-devel \
        zlib-ng-compat-devel && \
    dnf5 clean all

# Keep changing provenance out of the compiler stages.
FROM build-env-${AZURE_LINUX_MAJOR} AS provenance
ARG WSLG_VERSION="<current>"
ARG WSLG_COMMIT="<unknown>"
ARG WSLG_ARCH="x86_64"
ARG DIRECTX_HEADERS_VERSION="<unknown>"
ARG FREERDP_COMMIT="<unknown>"
ARG MESA_VERSION="<unknown>"
ARG PULSEAUDIO_COMMIT="<unknown>"
ARG WESTON_COMMIT="<unknown>"

# Fail fast if any required --build-arg is missing or still holds a
# placeholder value. We have to validate up-front because the values
# flow straight into /etc/versions.txt for supportability; a build
# that silently produced "wslg: <unknown>" in the VHD was previously
# a real footgun (CI misconfig surfacing 30 minutes into the build
# instead of in the first step).
#
# WSLG_ARCH is intentionally excluded from this loop -- it has a real
# default ("x86_64") and is never a placeholder value.
#
# The reject list is "" / "<unknown>" / "<current>" / "unknown":
#   - the angle-bracketed forms are the ARG defaults declared above and
#     mean "caller forgot --build-arg";
#   - bare "unknown" is reserved for "something went wrong" and is
#     deliberately NOT what build-and-export.sh falls back to (it uses
#     "dev" instead, which this loop permits).
RUN set -e; \
    for kv in "WSLG_VERSION=${WSLG_VERSION}" \
              "WSLG_COMMIT=${WSLG_COMMIT}" \
              "DIRECTX_HEADERS_VERSION=${DIRECTX_HEADERS_VERSION}" \
              "FREERDP_COMMIT=${FREERDP_COMMIT}" \
              "MESA_VERSION=${MESA_VERSION}" \
              "PULSEAUDIO_COMMIT=${PULSEAUDIO_COMMIT}" \
              "WESTON_COMMIT=${WESTON_COMMIT}"; do \
        name=${kv%%=*}; val=${kv#*=}; \
        case "$val" in \
            ""|"<unknown>"|"<current>"|"unknown") \
                echo "ERROR: required --build-arg $name is unset or a placeholder ('$val')." >&2; \
                echo "       Pass an explicit value, or run ./build-and-export.sh from the wslg/" >&2; \
                echo "       checkout (see CONTRIBUTING.md for the manual docker build recipe)." >&2; \
                exit 1 ;; \
        esac; \
    done; \
    echo "All 7 required --build-arg values present."

WORKDIR /work
RUN printf 'WSLg: %s\nArchitecture: %s\nBuilt: %s\nOS: %s\n\n' \
        "${WSLG_VERSION}" \
        "${WSLG_ARCH}" \
        "$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
        "$(. /etc/os-release && echo "${PRETTY_NAME}")" \
        > /work/versions.txt && \
    printf '%-16s %s\n' \
        'wslg:'            "${WSLG_COMMIT}" \
        'DirectX-Headers:' "${DIRECTX_HEADERS_VERSION}" \
        'FreeRDP:'         "${FREERDP_COMMIT}" \
        'mesa:'            "${MESA_VERSION}" \
        'pulseaudio:'      "${PULSEAUDIO_COMMIT}" \
        'weston:'          "${WESTON_COMMIT}" \
        >> /work/versions.txt

FROM build-env-${AZURE_LINUX_MAJOR} AS toolchain
ARG SYSTEMDISTRO_DEBUG_BUILD
ARG FREERDP_VERSION=3
ARG WSLG_ARCH=x86_64
WORKDIR /work
#
# Build runtime dependencies.
#

ENV BUILDTYPE=${SYSTEMDISTRO_DEBUG_BUILD:+debug}
ENV BUILDTYPE=${BUILDTYPE:-debugoptimized}

ENV BUILDTYPE_NODEBUGSTRIP=${SYSTEMDISTRO_DEBUG_BUILD:+debug}
ENV BUILDTYPE_NODEBUGSTRIP=${BUILDTYPE_NODEBUGSTRIP:-release}

# FreeRDP is always built with RelWithDebInfo
ENV BUILDTYPE_FREERDP=${BUILDTYPE_FREERDP:-RelWithDebInfo}

ENV WITH_DEBUG_FREERDP=${SYSTEMDISTRO_DEBUG_BUILD:+ON}
ENV WITH_DEBUG_FREERDP=${WITH_DEBUG_FREERDP:-OFF}

RUN echo "== System distro build types ==" && \
    echo "    BUILDTYPE:              ${BUILDTYPE}" && \
    echo "    BUILDTYPE_NODEBUGSTRIP: ${BUILDTYPE_NODEBUGSTRIP}" && \
    echo "    BUILDTYPE_FREERDP:      ${BUILDTYPE_FREERDP}" && \
    echo "    WITH_DEBUG_FREERDP:     ${WITH_DEBUG_FREERDP}"

ENV DESTDIR=/work/build
ENV PREFIX=/usr
# Match the /usr/lib layout used by FreeRDP, the Meson installs and debuginfo lists.
ENV PKG_CONFIG_PATH=${DESTDIR}${PREFIX}/lib/pkgconfig:${DESTDIR}${PREFIX}/lib/${WSLG_ARCH}-linux-gnu/pkgconfig:${DESTDIR}${PREFIX}/share/pkgconfig
ENV C_INCLUDE_PATH=${DESTDIR}${PREFIX}/include/freerdp${FREERDP_VERSION}:${DESTDIR}${PREFIX}/include/winpr${FREERDP_VERSION}:${DESTDIR}${PREFIX}/include/wsl/stubs:${DESTDIR}${PREFIX}/include
ENV CPLUS_INCLUDE_PATH=${C_INCLUDE_PATH}
ENV LIBRARY_PATH=${DESTDIR}${PREFIX}/lib
ENV LD_LIBRARY_PATH=${LIBRARY_PATH}
ENV CC=/usr/bin/gcc
ENV CXX=/usr/bin/g++

# Setup DebugInfo folder
COPY debuginfo /work/debuginfo
RUN sed -i 's/\r$//' /work/debuginfo/*.sh && chmod +x /work/debuginfo/*.sh

FROM toolchain AS mesa-build
# Build DirectX-Headers
COPY vendor/DirectX-Headers-1.0 /work/vendor/DirectX-Headers-1.0
WORKDIR /work/vendor/DirectX-Headers-1.0
RUN /usr/bin/meson setup --prefix=${PREFIX} --libdir=lib build \
        --buildtype=${BUILDTYPE_NODEBUGSTRIP} \
        -Dbuild-test=false && \
    ninja -C build -j8 install

# Mesa uses its hash-pinned wayland-protocols wrap on older build hosts.
COPY vendor/mesa /work/vendor/mesa
WORKDIR /work/vendor/mesa
COPY patches/mesa/ /work/patches/mesa/
RUN git apply --check /work/patches/mesa/0001-d3d12-import-bounds.patch && \
    git apply /work/patches/mesa/0001-d3d12-import-bounds.patch
RUN /usr/bin/meson setup --prefix=${PREFIX} --libdir=lib build \
        --buildtype=${BUILDTYPE_NODEBUGSTRIP} \
        -Dgallium-drivers=softpipe,d3d12 \
        -Dgallium-d3d12-video=disabled \
        -Dvulkan-drivers= \
        -Dllvm=disabled && \
    ninja -C build -j8 install

FROM toolchain AS audio-build
# Build PulseAudio
COPY vendor/pulseaudio /work/vendor/pulseaudio
WORKDIR /work/vendor/pulseaudio
COPY patches/pulseaudio/ /work/patches/pulseaudio/
RUN sed -i 's/\r$//' /work/patches/pulseaudio/000*.patch && \
    git apply /work/patches/pulseaudio/000*.patch && \
    printf '%s\n' '17.0-25-gc3305' > .tarball-version
RUN /usr/bin/meson setup --prefix=${PREFIX} --libdir=lib build \
        --buildtype=${BUILDTYPE_NODEBUGSTRIP} \
        -Ddatabase=simple \
        -Ddoxygen=false \
        -Dgsettings=disabled \
        -Dtests=false && \
    ninja -C build -j8 install

FROM toolchain AS freerdp-build
# Build FreeRDP
COPY vendor/FreeRDP /work/vendor/FreeRDP
WORKDIR /work/vendor/FreeRDP
# Run the portable resource-extent regression without building all FreeRDP tests.
RUN printf '%s\n' 'int TestGfxRedirValidation(int, char **);' \
    'int main(void) { return TestGfxRedirValidation(0, 0); }' > /tmp/gfxredir-test-main.c && \
    cc -std=c11 -Wall -Wextra -Werror \
      channels/gfxredir/server/test/TestGfxRedirValidation.c /tmp/gfxredir-test-main.c \
      -o /tmp/gfxredir-validation && /tmp/gfxredir-validation
RUN cmake -G Ninja \
        -B build \
        -DCMAKE_INSTALL_PREFIX=${PREFIX} \
        -DCMAKE_INSTALL_LIBDIR=${PREFIX}/lib \
        -DCMAKE_BUILD_TYPE=${BUILDTYPE_FREERDP} \
        -DWITH_DEBUG_ALL=${WITH_DEBUG_FREERDP} \
        -DWITH_ICU=ON \
        -DWITH_SERVER=ON \
        -DWITH_SERVER_CHANNELS=ON \
        -DCHANNEL_GFXREDIR=ON \
        -DWITH_FFMPEG=OFF \
        -DWITH_DSP_FFMPEG=OFF \
        -DWITH_VIDEO_FFMPEG=OFF \
        -DWITH_SWSCALE=OFF \
        -DWITH_KRB5=OFF \
        -DWITH_MANPAGES=OFF \
        -DWITH_CLIENT=OFF \
        -DWITH_CLIENT_COMMON=OFF \
        -DWITH_CLIENT_CHANNELS=OFF \
        -DWITH_CLIENT_INTERFACE=OFF \
        -DWITH_SYSTEMD=OFF \
        -DWITH_WAYLAND=OFF \
        -DWITH_X11=OFF \
        -DWITH_PROXY=OFF \
        -DWITH_SHADOW=OFF \
        -DWITH_SAMPLE=OFF && \
    ninja -C build -j8 install

# Follow the actual installed SONAMEs. A minor release may change file names.
RUN set -eu; \
    server="$DESTDIR/usr/lib/libfreerdp-server3.so"; \
    nm -D --defined-only "$server" > /tmp/server-symbols; \
    for symbol in gfxredir_server_context_new gfxredir_server_context_free; do \
        grep -E "[[:space:]]$symbol(@.*)?$" /tmp/server-symbols; \
    done; \
    find "$DESTDIR/usr/lib" -type f -name '*.so.*' -printf '/usr/lib/%P\n' > /tmp/freerdp.list; \
    for bin in winpr-hash winpr-makecert; do \
        if [ -f "$DESTDIR/usr/bin/$bin" ]; then echo "/usr/bin/$bin" >> /tmp/freerdp.list; fi; \
    done; \
    /work/debuginfo/strip_debuginfo.sh "FreeRDP" /tmp/freerdp.list

FROM freerdp-build AS channels-build
# Build rdpapplist RDP virtual channel plugin
COPY rdpapplist /work/rdpapplist
WORKDIR /work/rdpapplist
RUN /usr/bin/meson setup --prefix=${PREFIX} --libdir=lib build \
        --buildtype=${BUILDTYPE} && \
    ninja -C build -j8 install

RUN /work/debuginfo/strip_debuginfo.sh "rdpapplist" "/work/debuginfo/rdpapplist.list"

FROM channels-build AS weston-build
COPY --from=mesa-build /work/build/ /work/build/
# Build Weston
COPY vendor/weston /work/vendor/weston
WORKDIR /work/vendor/weston
RUN /usr/bin/meson setup --prefix=${PREFIX} --libdir=lib build \
        --buildtype=${BUILDTYPE} \
        -Dbackend-default=rdp \
        -Dbackend-drm=false \
        -Dbackend-drm-screencast-vaapi=false \
        -Dbackend-headless=false \
        -Dbackend-wayland=false \
        -Dbackend-x11=false \
        -Dbackend-fbdev=false \
        -Dcolor-management-colord=false \
        -Dscreenshare=false \
        -Dsystemd=false \
        -Dwslgd=true \
        -Dremoting=false \
        -Dpipewire=false \
        -Dshell-fullscreen=false \
        -Dcolor-management-lcms=false \
        -Dshell-ivi=false \
        -Dshell-kiosk=false \
        -Ddemo-clients=false \
        -Dsimple-clients=[] \
        -Dtools=[] \
        -Dresize-pool=false \
        -Dwcap-decode=false \
        -Dtest-junit-xml=false && \
    ninja -C build -j8 install

RUN grep -q '^#define HAVE_FREERDP_GFXREDIR_H 1' build/config.h && \
    grep -q '^#define HAVE_FREERDP_RDPAPPLIST_H 1' build/config.h && \
    /usr/bin/meson test -C build --print-errorlogs rdp-teardown wslgd-socket rdp-graphics-retry rdp-gpu-import && \
    TEST_WINPR=1 python3 tests/rdp-faults.py

RUN /work/debuginfo/strip_debuginfo.sh "weston" "/work/debuginfo/weston.list"

FROM freerdp-build AS daemon-build
# Build WSLGd Daemon
ENV CC=/usr/bin/clang
ENV CXX=/usr/bin/clang++

COPY WSLGd /work/WSLGd
WORKDIR /work/WSLGd
RUN /usr/bin/meson setup --prefix=${PREFIX} --libdir=lib build \
        --buildtype=${BUILDTYPE} && \
    ninja -C build -j8 install

RUN /usr/bin/meson test -C build --print-errorlogs child-environment rdp-launch

RUN /work/debuginfo/strip_debuginfo.sh "WSLGd" "/work/debuginfo/WSLGd.list"

# Merge installed files, including split debug information, before packaging.
FROM weston-build AS dev
COPY --from=audio-build /work/build/ /work/build/
COPY --from=daemon-build /work/build/ /work/build/
COPY --from=provenance /work/versions.txt /work/versions.txt

# Gather debuginfo to a tar file. strip_debuginfo.sh above already
# populated /work/build/debuginfo with per-binary .debug files; this
# is a no-op for SYSTEMDISTRO_DEBUG_BUILD builds because nothing was
# split out in the first place.
RUN if [ -z "$SYSTEMDISTRO_DEBUG_BUILD" ] ; then \
        echo "== Compress debug info: /work/debuginfo/system-debuginfo.tar.gz ==" && \
        tar -C /work/build/debuginfo -czf /work/debuginfo/system-debuginfo.tar.gz ./ ; \
    fi

########################################################################
########################################################################

## Create the distro image with just what's needed at runtime

FROM ${MARINER_IMAGE} AS runtime-base-3

RUN echo "== Install Core/UI Runtime Dependencies ==" && \
    tdnf update -y && \
    tdnf    install -y \
            busybox \
            ca-certificates \
            cairo \
            chrony \
            containerd2 \
            containernetworking-plugins \
            runc \
            dbus \
            dbus-glib \
            dhcpcd \
            docker-buildx \
            docker-cli \
            e2fsprogs \
            freefont \
            gzip \
            icu \
            iptables \
            kmod \
            libglvnd-gles \
            libinput \
            libjpeg-turbo \
            libltdl \
            libpng \
            librsvg2 \
            libsndfile \
            libwayland-client \
            libwayland-server \
            libwayland-cursor \
            libwebp \
            libXcursor \
            libxkbcommon \
            libXrandr \
            iproute \
            moby-engine \
            nftables \
            pango \
            procps-ng \
            rpm \
            sed \
            systemd-libs \
            tar \
            tzdata \
            util-linux \
            xcursor-themes \
            xorg-x11-server-Xwayland \
            xorg-x11-server-utils

# Install busybox utilities
RUN /sbin/busybox --install -s

# Remove unnecessary packages and files to reduce image size
ARG SYSTEMDISTRO_DEBUG_BUILD
RUN if [ -z "$SYSTEMDISTRO_DEBUG_BUILD" ] ; then \
        echo "== Removing unnecessary packages ==" && \
        # Remove build tools and packages not needed at runtime \
        rpm -e --nodeps \
            cracklib-dicts \
            gcc \
            gcc-c++ \
            libpkgconf \
            llvm \
            perl \
            pkgconf \
            pkgconf-m4 \
            pkgconf-pkg-config \
            python3 \
            python3-libs && \
        # Remove all perl subpackages \
        rpm -e --nodeps $(rpm -qa | grep -- '^perl-') && \
        # Remove all -devel packages \
        rpm -e --nodeps $(rpm -qa | grep -- '-devel') && \
        # Remove systemd components (except systemd-libs which is needed by weston) \
        rpm -e --nodeps $(rpm -qa | grep -- '^systemd-' | grep -v systemd-libs) && \
        # Remove orphaned packages \
        tdnf autoremove -y && \
        echo "== Removing unnecessary files ==" && \
        # Remove docs, man pages, locales, gtk-doc \
        rm -rf /usr/share/man /usr/share/info /usr/share/locale /usr/share/gtk-doc && \
        find /usr/share/doc -mindepth 1 -maxdepth 1 -type d -exec rm -rf {} + && \
        # Remove unused Mesa driver \
        rm -f /usr/lib64/dri/virtio_gpu_dri.so && \
        # Remove hardware database (not needed in WSL) \
        rm -rf /usr/share/hwdata/* && \
        # Remove temporary files, logs, caches, and systemd catalog \
        rm -rf /tmp/* /var/tmp/* /var/log/* /var/cache/* /usr/lib/systemd/catalog/*; \
    else \
        echo "== Install development aid packages ==" && \
        tdnf install -y \
             gdb \
             azurelinux-repos-debug \
             nano \
             vim \
             wayland-debuginfo \
             xorg-x11-server-debuginfo; \
    fi

# Clear the tdnf cache to make the image smaller
RUN tdnf clean all

# Install only runtime packages on Azure Linux 4. Do not force-remove RPMs
# from the dependency graph or copy libraries from the Azure Linux 3 image.
FROM ${AZURE_LINUX_4_IMAGE} AS runtime-base-4
ARG SYSTEMDISTRO_DEBUG_BUILD
RUN . /etc/os-release && test "$ID:${VERSION_ID%%.*}" = azurelinux:4 && \
    dnf5 -y --setopt=install_weak_deps=False upgrade && \
    dnf5 -y --setopt=install_weak_deps=False install \
        adwaita-cursor-theme alsa-lib bash busybox ca-certificates cairo chrony \
        containerd containernetworking-plugins dbus-daemon dbus-glib dbus-tools \
        dbus-x11 dejavu-sans-fonts dhcpcd docker-buildx docker-cli e2fsprogs \
        expat findutils fontconfig glibc-common grep gzip iproute iptables kmod \
        libatomic libcap libdrm libepoxy libevdev libglvnd-gles libgudev libicu libinput \
        libjpeg-turbo libpciaccess libpng librsvg2 libsndfile libstdc++ \
        libtool-ltdl libusb1 libwayland-client libwayland-cursor libwayland-egl \
        libwayland-server libwebp libxcb libxkbcommon libxml2 libICE libSM \
        libX11 libXcursor libXdamage libXext libXfixes libXi libXrandr \
        libXrender libxshmfence libXtst libXxf86vm moby-engine nftables \
        openssl-libs pam pango pixman procps-ng rpm runc sed shadow-utils \
        sqlite-libs systemd-libs tar tzdata util-linux virglrenderer-test-server xkbcomp xkeyboard-config \
        xorg-x11-server-Xwayland xset && \
    if [ -n "$SYSTEMDISTRO_DEBUG_BUILD" ]; then \
        dnf5 -y install gdb gdb-gdbserver nano vim-enhanced; \
    fi && \
    dnf5 clean all && \
    "$(command -v busybox)" --install -s && \
    ln -s Adwaita /usr/share/icons/whiteglass

# Vtest is an opt-in diagnostic service on Azure Linux 4 only.
COPY --chmod=0755 config/wslg-virgl /usr/libexec/wslg-virgl
RUN sed -i 's/\r$//' /usr/libexec/wslg-virgl && \
    /usr/bin/sh -n /usr/libexec/wslg-virgl && \
    test -x /usr/bin/virgl_test_server && \
    grep -aq 'socket-path' /usr/bin/virgl_test_server && \
    grep -aq 'use-egl-surfaceless' /usr/bin/virgl_test_server

FROM runtime-base-${AZURE_LINUX_MAJOR} AS runtime

# Create wslg user.
RUN useradd -u 1000 --create-home wslg && \
    mkdir /home/wslg/.config && \
    chown wslg /home/wslg/.config

# PulseAudio is built from source rather than installed as an RPM. Provide
# the service identity referenced by its D-Bus policy without running it as root.
RUN set -eu; \
    if ! getent group pulse >/dev/null; then groupadd --system pulse; fi; \
    if ! getent passwd pulse >/dev/null; then \
        useradd --system --gid pulse --home-dir /var/run/pulse --shell /sbin/nologin pulse; \
    fi; \
    getent passwd pulse >/dev/null

# Copy config files.
COPY config/wsl.conf /etc/wsl.conf
COPY config/weston.ini /home/wslg/.config/weston.ini
COPY config/local.conf /etc/fonts/local.conf

# Copy default icon file.
COPY resources/linux.png /usr/share/icons/wsl/linux.png

# Copy the built artifacts from the build stage.
COPY --from=dev /work/build/usr/ /usr/
COPY --from=dev /work/build/etc/ /etc/

# Append WSLg setttings to pulseaudio.
COPY config/default_wslg.pa /etc/pulse/default_wslg.pa
RUN cat /etc/pulse/default_wslg.pa >> /etc/pulse/default.pa
RUN rm /etc/pulse/default_wslg.pa

# Copy the licensing information for PulseAudio
COPY --from=audio-build /work/vendor/pulseaudio/GPL \
                /work/vendor/pulseaudio/LGPL \
                /work/vendor/pulseaudio/LICENSE \
                /work/vendor/pulseaudio/NEWS \
                /work/vendor/pulseaudio/README /usr/share/doc/pulseaudio/

# Copy the licensing information for Weston
COPY --from=dev /work/vendor/weston/COPYING /usr/share/doc/weston/COPYING

# Copy the licensing information for FreeRDP
COPY --from=dev /work/vendor/FreeRDP/LICENSE /usr/share/doc/FreeRDP/LICENSE

# copy the documentation and licensing information for mesa
COPY --from=mesa-build /work/vendor/mesa/docs /usr/share/doc/mesa/

# WSLGd shares /usr/share/doc at /mnt/wslg/doc. Run this opt-in launcher
# in the user distribution, where Waydroid and the session bus live.
COPY samples/waydroid/wslg_waydroid.py samples/waydroid/README.md \
    samples/waydroid/frame_bridge.py samples/waydroid/frame_bridge.c /usr/share/doc/wslg/waydroid/

COPY --from=dev /work/versions.txt /etc/versions.txt

# Resolve the staged libraries and check the image before exporting a VHD.
RUN set -e; \
    mkdir -p /etc/ld.so.conf.d; \
    printf '%s\n' /usr/lib /usr/lib/pulseaudio > /etc/ld.so.conf.d/wslg.conf; \
    ldconfig; \
    if [ -x /usr/libexec/wslg-virgl ]; then \
        rpm -q virglrenderer-test-server >> /etc/versions.txt; \
        set -- /usr/bin/virgl_test_server; \
    fi; \
    for binary in "$@" /usr/lib/libEGL_mesa.so.0 /usr/lib/dri/d3d12_dri.so \
        /usr/bin/WSLGd /usr/lib/libfreerdp-server3.so /usr/lib/libweston-*/rdp-backend.so \
        /usr/lib/libweston-*/xwayland.so /usr/lib/libweston-*/gl-renderer.so \
        /usr/lib/weston/rdprail-shell.so /usr/lib/weston/wslgd-notify.so \
        /usr/lib/rdpapplist/librdpapplist-server.so \
        /usr/lib/pulseaudio/modules/module-rdp-sink.so \
        /usr/lib/pulseaudio/modules/module-rdp-source.so; do \
        test -f "$binary" || { echo "Missing runtime artifact: $binary" >&2; exit 1; }; \
        deps=$(ldd "$binary" 2>&1) || { echo "$binary: $deps" >&2; exit 1; }; \
        if echo "$deps" | grep -q 'not found'; then \
            echo "$binary: $deps" >&2; exit 1; \
        fi; \
    done; \
    /usr/bin/weston --version && /usr/bin/pulseaudio --version && \
    /usr/bin/Xwayland -version

CMD /usr/bin/WSLGd
