// Licensed under the MIT license.
// In-process test double for the NDK calls. Use an intentionally padded stride.
#include <assert.h>
#include <stdint.h>

typedef struct {
    int32_t width, height, stride, format;
    void *bits;
    uint32_t reserved[6];
} WindowBuffer;

typedef struct {
    uint32_t width, height, layers, format;
    uint64_t usage;
    uint32_t stride, rfu0;
    uint64_t rfu1;
} Desc;

static unsigned char data[1031 * 608 * 4];
static int ready, polls, locked, corrupt;

int AImageReader_new(int w, int h, int fmt, int count, void **reader) {
    assert(w == 1024 && h == 608 && fmt == 1 && count == 2);
    *reader = data;
    return 0;
}

int AImageReader_getWindow(void *reader, void **window) {
    *window = reader;
    return 0;
}

void AImageReader_delete(void *reader) {
    assert(reader == data && !locked && !ready);
}

int ANativeWindow_lock(void *win, WindowBuffer *dst, void *damage) {
    assert(win == data && !locked && !ready && !damage);
    locked = 1;
    *dst = (WindowBuffer){1024, 608, 1031, 1, data, {0}};
    return 0;
}

int ANativeWindow_unlockAndPost(void *win) {
    assert(locked && win == data);
    locked = 0;
    ready = 1;
    return 0;
}

int AImageReader_acquireNextImage(void *reader, void **image) {
    assert(ready);
    if (!polls++) return -30001;
    *image = reader;
    return 0;
}

void AImage_delete(void *image) {
    assert(image == data && ready && !locked);
    ready = 0;
}

int AImage_getHardwareBuffer(const void *image, void **buf) {
    *buf = (void *)image;
    return 0;
}

void AHardwareBuffer_describe(const void *buf, Desc *dst) {
    assert(buf == data);
    *dst = (Desc){1024, 608, 1, 1, 3, 1031, 0, 0};
}

int AHardwareBuffer_lock(void *buf, uint64_t usage, int fence, const void *rect, void **plane) {
    assert(buf == data && usage == 3 && fence == -1 && ready && !locked && !rect);
    locked = 1;
    if (corrupt && polls == 3) data[4] ^= 1;
    *plane = buf;
    return 0;
}

int AHardwareBuffer_unlock(void *buf, int *fence) {
    assert(locked && buf == data && !fence);
    locked = 0;
    return 0;
}

void mock_corrupt(void) {
    corrupt = 1;
}
