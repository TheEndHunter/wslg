// Licensed under the MIT license.
// A bounded RGBA stream between two Android processes. Keep vendor EGL out
// of the process loading libgui. LOCAL_TEST uses desktop EGL and a fake queue.
#define _GNU_SOURCE
#include <dlfcn.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

enum { WIDTH = 1024, HEIGHT = 608, MAX_FRAMES = 600 };

#ifndef LOCAL_TEST
extern void __libc_init(void *, void *, int (*)(int, char **, char **), void *);
static int run(int, char **, char **);

void start_bridge(void *args) {
    // Bionic's startup routine consumes the kernel stack and an empty
    // constructor table. No host C runtime or Android SDK is linked.
    void *empty[16] = {0};
    __libc_init(args, NULL, run, empty);
    _exit(2);
}
#if defined(__x86_64__)
__asm__(".text\n.global _start\n_start:\nmov %rsp,%rdi\nand $-16,%rsp\ncall start_bridge\n");
#elif defined(__aarch64__)
__asm__(".text\n.global _start\n_start:\nmov x0,sp\nb start_bridge\n");
#else
#error Native bootstrap supports only x86_64 and aarch64
#endif
#endif

static int hardware(const char *r) {
    return r && strstr(r, "virgl (D3D12 (") == r &&
           !strstr(r, "llvmpipe") && !strstr(r, "softpipe") &&
           !strstr(r, "SwiftShader") && !strstr(r, "WARP") &&
           !strstr(r, "Basic Render") && !strstr(r, "Software");
}

#define EGL(ret, name, args) ret (*name)args = dlsym(lib, #name); \
    if (!name) { dprintf(2, "Missing %s\n", #name); return 3; }
#define GLES(ret, name, args) ret (*name)args = eglGetProcAddress(#name); \
    if (!name && gles) name = dlsym(gles, #name); \
    if (!name) { dprintf(2, "Missing %s\n", #name); return 4; }
#define CHECK(expr) do { if (!(expr)) { dprintf(2, "%s failed, EGL error 0x%x\n", #expr, eglGetError()); return 5; } } while (0)

// Android NDK types for 64-bit processes.
typedef struct {
    uint32_t width, height, layers, format;
    uint64_t usage;
    uint32_t stride, rfu0;
    uint64_t rfu1;
} Desc;
typedef struct {
    int32_t width, height, stride, format;
    void *bits;
    uint32_t reserved[6];
} WindowBuffer;
_Static_assert(sizeof(Desc)==40 && sizeof(WindowBuffer)==48, "NDK 64-bit layout");

#define SYM(h, ret, name, args) ret (*name)args = dlsym(h, #name); \
    if (!name) { dprintf(2, "Missing Android symbol %s\n", #name); return 14; }
#define STATUS(call) do { int rc = (call); if (rc != 0) { dprintf(2, "%s failed: %d\n", #call, rc); return 15; } } while (0)

static int verify(const unsigned char *p, int w, int h, int row, int pixel, int bytes, int flip, int phase) {
    if (!p || w < 2 || h < 2 || pixel < 4 || row < 0 || bytes < 0 ||
        (long)row < (long)pixel*(w-1)+4 ||
        (long)row*(h-1)+(long)pixel*(w-1)+4 > bytes) return -1;
    int good = 0;
    for (int y = 0; y < h; y++) for (int x = 0; x < w; x++) {
        const unsigned char *q = p+(long)y*row+(long)x*pixel;
        int a = (x >= w/2)^(phase&1), b = (y >= h/2)^flip ^ ((phase>>1)&1);
        if (q[0] == a*255 && q[1] == b*255 && q[2] == (1-a)*255 && q[3] == 255) good++;
    }
    return good;
}

static int store(WindowBuffer *dst, const unsigned char *pixels, int w, int h) {
    if (!dst->bits || dst->width != w || dst->height != h || dst->stride < w ||
       dst->stride > 65536 || dst->format != 1) return 0;
    for (int y = 0; y < h; y++) {
        unsigned char *out = (unsigned char *)dst->bits+4L*dst->stride*y;
        const unsigned char *src = pixels+4L*w*(h-y-1);
        memcpy(out, src, 4L*w);
    }
    return 1;
}

// The copy and post path works with a CPU-writable RGBA8888 ANativeWindow.
// The benchmark obtains that window from a private ImageReader.

static int post_rgba(void *nw, void *win, const unsigned char *p, int w, int h) {
    SYM(nw, int, ANativeWindow_lock, (void *, WindowBuffer *, void *))
    SYM(nw, int, ANativeWindow_unlockAndPost, (void *))
    WindowBuffer dst = {0};
    STATUS(ANativeWindow_lock(win, &dst, NULL));
    int wrote = store(&dst, p, w, h);
    STATUS(ANativeWindow_unlockAndPost(win));
    if (!wrote) {
        dprintf(2, "Unexpected layout: %dx%d stride=%d format=%d\n",
                dst.width, dst.height, dst.stride, dst.format);
        return 16;
    }
    return 0;
}

static int check_queue(void *nw, void *media, void *reader, int w, int h, int phase) {
    SYM(media, int, AImageReader_acquireNextImage, (void *, void **))
    SYM(media, void, AImage_delete, (void *))
    SYM(media, int, AImage_getHardwareBuffer, (const void *, void **))
    SYM(nw, void, AHardwareBuffer_describe, (const void *, Desc *))
    SYM(nw, int, AHardwareBuffer_lock, (void *, uint64_t, int, const void *, void **))
    SYM(nw, int, AHardwareBuffer_unlock, (void *, int *))
    void *img = NULL;
    int rc = 0;
    for (int tries = 0; tries < 50; tries++) {
        rc = AImageReader_acquireNextImage(reader, &img);
        if (rc != -30001) break;
        usleep(10000);
    }
    if (rc != 0 || !img) { dprintf(2, "AImageReader_acquireNextImage: %d\n", rc); return 15; }
    void *buf = NULL, *plane = NULL;
    STATUS(AImage_getHardwareBuffer(img, &buf));
    if (!buf) return 17;
    Desc desc = {0};
    AHardwareBuffer_describe(buf, &desc);
    if (desc.width != (unsigned)w || desc.height != (unsigned)h || desc.format != 1 ||
       desc.stride < (unsigned)w || desc.stride > 65536) {
       dprintf(2, "Unexpected queue layout %ux%u stride=%u format=%u\n",
               desc.width, desc.height, desc.stride, desc.format);
       return 17;
    }
    STATUS(AHardwareBuffer_lock(buf, 3, -1, NULL, &plane));
    int row = 4*(int)desc.stride;
    int good = verify(plane, w, h, row, 4, row*h, 1, phase);
    STATUS(AHardwareBuffer_unlock(buf, NULL));
    AImage_delete(img);
    if (good != w*h) {
        dprintf(2, "Queue frame %d: %d/%d pixels correct\n", phase, good, w*h);
        return 17;
    }
    return 0;
}

// One frame in flight. The queue acknowledges only a complete, verified post.
// EOF on either pipe ends the peer, including on a failed renderer or queue.
static unsigned char pixels[WIDTH * HEIGHT * 4];

static int transfer(int fd, int writing) {
    size_t done = 0;
    while (done < sizeof(pixels)) {
        size_t left = sizeof(pixels) - done;
        ssize_t n = writing ? write(fd, pixels + done, left)
                            : read(fd, pixels + done, left);
        if (n <= 0) return 21;
        done += (size_t)n;
    }
    return 0;
}

static int64_t now(clockid_t clock) {
    struct timespec ts;
    if (clock_gettime(clock, &ts)) _exit(22);
    return (int64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

static int compare_ns(const void *a, const void *b) {
    int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;
    return (x > y) - (x < y);
}

static int queue(int fd, int ack, int frames) {
#ifdef LOCAL_TEST
    void *nw = dlopen(NULL, RTLD_NOW);
    void *media = nw;
#else
    // No vendor Mesa in this process. Use the Android framework's own EGL.
    void *platform = dlopen("/system/lib64/libEGL.so", RTLD_NOW|RTLD_GLOBAL);
    if (!platform) { dprintf(2, "System EGL load: %s\n", dlerror()); return 14; }
    void *sync = dlsym(platform, "eglDestroySyncKHR");
    if (!sync) { dprintf(2, "System EGL symbol: %s\n", dlerror()); return 14; }
    Dl_info provider = {0};
    dprintf(1, "eglDestroySyncKHR provider: %s\n",
        dladdr(sync, &provider) && provider.dli_fname ? provider.dli_fname : "unknown");
    void *nw = dlopen("/system/lib64/libnativewindow.so", RTLD_NOW);
    if (!nw) { dprintf(2, "Native window: %s\n", dlerror()); return 14; }
    void *gui = dlopen("/system/lib64/libgui.so", RTLD_NOW);
    if (!gui) { dprintf(2, "Android GUI load: %s\n", dlerror()); return 14; }
    void *media = dlopen("libmediandk.so", RTLD_NOW);
    if (!media) { dprintf(2, "Media NDK load: %s\n", dlerror()); return 14; }
#endif
    SYM(media, int, AImageReader_new, (int, int, int, int, void **))
    SYM(media, int, AImageReader_getWindow, (void *, void **))
    SYM(media, void, AImageReader_delete, (void *))
    void *reader = NULL, *win = NULL;
    dprintf(1, "Creating private Android ImageReader, 1024x608 RGBA8888\n");
    STATUS(AImageReader_new(WIDTH, HEIGHT, 1, 2, &reader));
    STATUS(AImageReader_getWindow(reader, &win));
    int64_t start = 0;
    for (int i = 0; i <= frames; i++) {
        if (i == 1) start = now(CLOCK_PROCESS_CPUTIME_ID);
        if (transfer(fd, 0)) return 21;
        int rc = post_rgba(nw, win, pixels, WIDTH, HEIGHT);
        if (rc) return rc;
        rc = check_queue(nw, media, reader, WIDTH, HEIGHT, i);
        if (rc) return rc;
        if (write(ack, &i, sizeof(i)) != sizeof(i)) return 21;
    }
    double cpu = (now(CLOCK_PROCESS_CPUTIME_ID) - start) / (1e6 * frames);
    AImageReader_delete(reader);
    dprintf(1, "Queue CPU %.3f ms/frame\n", cpu);
    dprintf(1, "PASS queue %d\n", frames);
    return 0;
}

static int render(int fd, int ack, int frames, int virpipe, const char *socket) {
#ifdef LOCAL_TEST
    (void)socket;
    setenv("LIBGL_ALWAYS_SOFTWARE", "1", 1);
    const char *path = "libEGL.so.1";
    void *gles = NULL;
#else
    const char *path = virpipe ? "/vendor/lib64/egl/libEGL_mesa.so" : "/system/lib64/libEGL.so";
    if (virpipe && (setenv("VTEST_SOCKET_NAME", socket, 1) ||
                    setenv("LIBGL_ALWAYS_SOFTWARE", "1", 1) ||
                    setenv("GALLIUM_DRIVER", "virpipe", 1) ||
                    setenv("MESA_ANDROID_NO_KMS_SWRAST", "1", 1) ||
                    setenv("MESA_SHADER_CACHE_DISABLE", "true", 1))) return 2;
    void *gles = virpipe ? NULL : dlopen("/system/lib64/libGLESv2.so", RTLD_NOW);
#endif
    void *lib = dlopen(path, RTLD_NOW);
    if (!lib) { dprintf(2, "EGL load failed: %s\n", dlerror()); return 3; }
    EGL(int, eglGetError, (void))
#ifndef LOCAL_TEST
    EGL(void *, eglGetDisplay, (void *))
#else
    EGL(void *, eglGetPlatformDisplay, (unsigned, void *, const intptr_t *))
#endif
    EGL(unsigned, eglInitialize, (void *, int *, int *))
    EGL(unsigned, eglBindAPI, (unsigned))
    EGL(unsigned, eglChooseConfig, (void *, const int *, void **, int, int *))
    EGL(void *, eglCreateContext, (void *, void *, void *, const int *))
    EGL(void *, eglCreatePbufferSurface, (void *, void *, const int *))
    EGL(unsigned, eglMakeCurrent, (void *, void *, void *, void *))
    EGL(void *, eglGetProcAddress, (const char *))
    EGL(unsigned, eglDestroySurface, (void *, void *))
    EGL(unsigned, eglDestroyContext, (void *, void *))
    EGL(unsigned, eglTerminate, (void *))
#ifdef LOCAL_TEST
    void *d = eglGetPlatformDisplay(0x31dd, NULL, NULL);
#else
    void *d = eglGetDisplay(NULL);
#endif
    CHECK(d);
    int major = 0, minor = 0;
    CHECK(eglInitialize(d, &major, &minor));
    dprintf(1, "EGL %d.%d initialized\n", major, minor);
    CHECK(eglBindAPI(0x30a0));  // EGL_OPENGL_ES_API
    // Prefer a pbuffer-capable RGB config. The draw target is a separate FBO.
    const int cfg[] = {0x3040, 4, 0x3033, 1, 0x3024, 5, 0x3023, 5, 0x3022, 5, 0x3038};
    const int ctx[] = {0x3098, 2, 0x3038}, surf[] = {0x3057, 8, 0x3056, 8, 0x3038};
    void *config = NULL, *surface = NULL;
    int n = 0;
    CHECK(eglChooseConfig(d, cfg, &config, 1, &n));
    if (n) surface = eglCreatePbufferSurface(d, config, surf);
    if (!surface) {
        dprintf(1, "Trying a context without a default surface\n");
        (void)eglGetError();
    }
    void *context = eglCreateContext(d, config, NULL, ctx);
    CHECK(context);
    CHECK(eglMakeCurrent(d, surface, surface, context));
    GLES(const unsigned char *, glGetString, (unsigned))
    GLES(unsigned, glGetError, (void))
    GLES(void, glGenFramebuffers, (int, unsigned *))
    GLES(void, glBindFramebuffer, (unsigned, unsigned))
    GLES(void, glGenRenderbuffers, (int, unsigned *))
    GLES(void, glBindRenderbuffer, (unsigned, unsigned))
    GLES(void, glRenderbufferStorage, (unsigned, unsigned, int, int))
    GLES(void, glFramebufferRenderbuffer, (unsigned, unsigned, unsigned, unsigned))
    GLES(unsigned, glCheckFramebufferStatus, (unsigned))
    GLES(void, glClearColor, (float, float, float, float))
    GLES(void, glClear, (unsigned))
    GLES(void, glEnable, (unsigned))
    GLES(void, glScissor, (int, int, int, int))
    GLES(void, glReadPixels, (int, int, int, int, unsigned, unsigned, void *))
    GLES(void, glFinish, (void))
    const char *renderer = (const char *)glGetString(0x1f01);
    if (!renderer) { dprintf(2, "Missing GL_RENDERER\n"); return 6; }
    dprintf(1, "GL_RENDERER: %s\nGL_VERSION: %s\n", renderer, glGetString(0x1f02));
    int gpu = hardware(renderer);
    unsigned fbo = 0, rb = 0;
    int w = WIDTH, h = HEIGHT;
    glGenFramebuffers(1, &fbo);
    glBindFramebuffer(0x8d40, fbo);
#ifndef LOCAL_TEST
    if (virpipe ? !gpu : !strstr(renderer, "SwiftShader")) {
        dprintf(2, "Unexpected renderer, aborting\n");
        return 10;
    }
#else
    if (gpu || virpipe) return 10;
#endif
    glGenRenderbuffers(1, &rb);
    glBindRenderbuffer(0x8d41, rb);
    glRenderbufferStorage(0x8d41, 0x8056, w, h);  // GL_RGBA4
    glFramebufferRenderbuffer(0x8d40, 0x8ce0, 0x8d41, rb);
    unsigned status = glCheckFramebufferStatus(0x8d40);
    if (!fbo || status != 0x8cd5) {
        dprintf(2, "FBO status 0x%x, GL error 0x%x\n", status, glGetError()); return 7;
    }
    glEnable(0x0c11);
    int64_t latency[MAX_FRAMES], start = 0, cpu_start = 0, render_ns = 0;
    // Warm up the entire path, including the consumer, before timing.
    for (int i = 0; i <= frames; i++) {
        if (i == 1) {
            start = now(CLOCK_MONOTONIC);
            cpu_start = now(CLOCK_PROCESS_CPUTIME_ID);
        }
        int64_t begin = now(CLOCK_MONOTONIC);
        for (int y = 0; y < 2; y++) for (int x = 0; x < 2; x++) {
            int a = x ^ (i&1), b = y ^ ((i>>1)&1);
            glScissor(x*w/2, y*h/2, w/2, h/2);
            glClearColor(a, b, 1-a, 1);
            glClear(0x4000);
        }
        glReadPixels(0, 0, w, h, 0x1908, 0x1401, pixels);
        glFinish();
        unsigned err = glGetError();
        if (err) { dprintf(2, "GL readback error 0x%x\n", err); return 8; }
        if (i) render_ns += now(CLOCK_MONOTONIC) - begin;
        if (verify(pixels, w, h, w*4, 4, sizeof(pixels), 0, i) != w*h) {
            dprintf(2, "Bad GL readback on frame %d\n", i);
            return 9;
        }
        int received = -1;
        if (transfer(fd, 1) || read(ack, &received, sizeof(received)) != sizeof(received)
            || received != i) {
            dprintf(2, "Stream interrupted on frame %d\n", i);
            return 21;
        }
        if (i) latency[i-1] = now(CLOCK_MONOTONIC) - begin;
    }
    int64_t elapsed = now(CLOCK_MONOTONIC) - start;
    int64_t cpu = now(CLOCK_PROCESS_CPUTIME_ID) - cpu_start;
    qsort(latency, frames, sizeof(*latency), compare_ns);
    eglMakeCurrent(d, NULL, NULL, NULL);
    if (surface) eglDestroySurface(d, surface);
    eglDestroyContext(d, context);
    eglTerminate(d);
    dprintf(1, "Verified %.2f fps | mean %.3f ms | p95 %.3f ms | GL + readback %.3f ms/frame"
               " | producer CPU %.3f ms/frame\n",
            1e9 * frames / elapsed, elapsed / (1e6 * frames),
            latency[(frames * 95 + 99) / 100 - 1] / 1e6, render_ns / (1e6 * frames),
            cpu / (1e6 * frames));
    dprintf(1, "PASS render %d\n", frames);
    return 0;
}

static int number(const char *p) {
    int n = 0;
    for (; *p; p++) {
        if (*p < '0' || *p > '9' || n > 100000) return -1;
        n = n * 10 + *p - '0';
    }
    return n;
}

#ifdef LOCAL_TEST
int main(int argc, char **argv, char **env)
#else
static int run(int argc, char **argv, char **env)
#endif
{
    (void)env;
#ifdef LOCAL_TEST
    extern void mock_corrupt(void);
    if (argc == 6 && !strcmp(argv[2], "corrupt")) mock_corrupt();
#endif
    if (argc != 6) return 2;
    int fd = number(argv[3]), ack = number(argv[4]), count = number(argv[5]);
    if (fd < 3 || ack < 3 || fd == ack || count < 1 || count > MAX_FRAMES) return 2;
#ifndef LOCAL_TEST
    if (getuid() != 1000 || getgid() != 1000) return 2;
#endif
    alarm(120);
    if (!strcmp(argv[1], "queue")) return queue(fd, ack, count);
    int virpipe = !strcmp(argv[1], "virpipe");
    if (!virpipe && strcmp(argv[1], "swiftshader")) return 2;
    int rc = render(fd, ack, count, virpipe, argv[2]);
    // Reserve a distinct exit for unavailability before the first readback.
    if ((rc >= 3 && rc <= 7) || rc == 10) return 40;
    return rc;
}
