// Alternate two shared inputs: GLES keeps one real frame until the next midpoint consumes it.
#include "../../include/adreno_framegen.h"
#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES3/gl3.h>
#include <GLES2/gl2ext.h>
#include <unistd.h>
#include <stdlib.h>
#include <string.h>

extern pthread_mutex_t g_vk_queue_mu;
typedef struct {
    vkimg_t *im;
    EGLImageKHR egl;
    GLuint tex;
} shared_t;
typedef struct {
    VkCommandBuffer release, acquire;
    VkSemaphore to_gl, to_vk;
    VkFence recycled;
} flight_t;
static struct {
    EGLDisplay display;
    EGLContext context;
    EGLSurface surface;
    shared_t input[2], output;
    afg_context filter;
    int w, h, index, history, initialized, failed;
    VkCommandPool pool;
    VkCommandBuffer cmd;
    flight_t slots[3];
    unsigned slot;
    PFN_vkGetSemaphoreFdKHR export_fd;
    PFN_vkImportSemaphoreFdKHR import_fd;
    PFNEGLCREATESYNCKHRPROC create_sync;
    PFNEGLDESTROYSYNCKHRPROC destroy_sync;
    PFNEGLWAITSYNCKHRPROC wait_sync;
    PFNEGLDUPNATIVEFENCEFDANDROIDPROC dup_fd;
    PFNEGLCREATEIMAGEKHRPROC create_image;
    PFNEGLDESTROYIMAGEKHRPROC destroy_image;
    PFNEGLGETNATIVECLIENTBUFFERANDROIDPROC native_buffer;
    PFNGLEGLIMAGETARGETTEXTURE2DOESPROC bind_image;
} fg;
static int make_shared(shared_t *s) {
    AHardwareBuffer_Desc desc = {fg.w, fg.h, 1, AHARDWAREBUFFER_FORMAT_R8G8B8A8_UNORM,
                                 AHARDWAREBUFFER_USAGE_GPU_COLOR_OUTPUT | AHARDWAREBUFFER_USAGE_GPU_SAMPLED_IMAGE};
    AHardwareBuffer *ahb = NULL;
    if (AHardwareBuffer_allocate(&desc, &ahb))
        return 0;
    s->im = vk_import_color_ahb(ahb, fg.w, fg.h, VK_IMAGE_USAGE_TRANSFER_DST_BIT | VK_IMAGE_USAGE_COLOR_ATTACHMENT_BIT);
    EGLint attr[] = {EGL_IMAGE_PRESERVED_KHR, EGL_TRUE, EGL_NONE};
    s->egl = fg.create_image(fg.display, EGL_NO_CONTEXT, EGL_NATIVE_BUFFER_ANDROID, fg.native_buffer(ahb), attr);
    AHardwareBuffer_release(ahb);
    if (!s->im || !s->egl)
        return 0;
    glGenTextures(1, &s->tex);
    glBindTexture(GL_TEXTURE_2D, s->tex);
    afg_texture_params(GL_LINEAR);
    fg.bind_image(GL_TEXTURE_2D, s->egl);
    return !glGetError();
}
static int setup(int w, int h) {
    fg.w = w;
    fg.h = h;
    fg.display = eglGetDisplay(EGL_DEFAULT_DISPLAY);
    if (!eglInitialize(fg.display, NULL, NULL))
        return 0;
    EGLint attrs[] = {EGL_RENDERABLE_TYPE, EGL_OPENGL_ES3_BIT, EGL_SURFACE_TYPE, EGL_PBUFFER_BIT, EGL_RED_SIZE, 8, EGL_NONE};
    EGLConfig cfg;
    EGLint count = 0;
    if (!eglChooseConfig(fg.display, attrs, &cfg, 1, &count) || !count)
        return 0;
    EGLint ver[] = {EGL_CONTEXT_CLIENT_VERSION, 3, EGL_NONE}, size[] = {EGL_WIDTH, 1, EGL_HEIGHT, 1, EGL_NONE};
    fg.context = eglCreateContext(fg.display, cfg, EGL_NO_CONTEXT, ver);
    fg.surface = eglCreatePbufferSurface(fg.display, cfg, size);
    if (!fg.context || !fg.surface || !eglMakeCurrent(fg.display, fg.surface, fg.surface, fg.context))
        return 0;
    fg.create_image = (void *)eglGetProcAddress("eglCreateImageKHR");
    fg.destroy_image = (void *)eglGetProcAddress("eglDestroyImageKHR");
    fg.native_buffer = (void *)eglGetProcAddress("eglGetNativeClientBufferANDROID");
    fg.bind_image = (void *)eglGetProcAddress("glEGLImageTargetTexture2DOES");
    if (!fg.create_image || !fg.destroy_image || !fg.native_buffer || !fg.bind_image)
        return 0;
    if (!make_shared(&fg.input[0]) || !make_shared(&fg.input[1]) || !make_shared(&fg.output))
        return 0;
    const char *scale = getenv("DM_FRAMEGEN_SCALE");
    fg.filter.scale = scale && !strcmp(scale, "2") ? 2 : 1;
    if (!afg_init(&fg.filter, w, h))
        return 0;
    VkCommandPoolCreateInfo pool = {VK_STRUCTURE_TYPE_COMMAND_POOL_CREATE_INFO, NULL, VK_COMMAND_POOL_CREATE_RESET_COMMAND_BUFFER_BIT,
                                    V.qf};
    fg.export_fd = (void *)vkGetDeviceProcAddr(V.dev, "vkGetSemaphoreFdKHR");
    fg.import_fd = (void *)vkGetDeviceProcAddr(V.dev, "vkImportSemaphoreFdKHR");
    fg.create_sync = (void *)eglGetProcAddress("eglCreateSyncKHR");
    fg.destroy_sync = (void *)eglGetProcAddress("eglDestroySyncKHR");
    fg.wait_sync = (void *)eglGetProcAddress("eglWaitSyncKHR");
    fg.dup_fd = (void *)eglGetProcAddress("eglDupNativeFenceFDANDROID");
    if (!fg.export_fd || !fg.import_fd || !fg.create_sync || !fg.destroy_sync || !fg.wait_sync || !fg.dup_fd)
        return 0;
    if (vkCreateCommandPool(V.dev, &pool, NULL, &fg.pool))
        return 0;
    VkFenceCreateInfo fence = {VK_STRUCTURE_TYPE_FENCE_CREATE_INFO, NULL, VK_FENCE_CREATE_SIGNALED_BIT};
    VkExportSemaphoreCreateInfo ext = {VK_STRUCTURE_TYPE_EXPORT_SEMAPHORE_CREATE_INFO, NULL,
                                       VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_SYNC_FD_BIT};
    for (unsigned i = 0; i < 3; i++) {
        flight_t *slot = &fg.slots[i];
        VkSemaphoreCreateInfo sc = {VK_STRUCTURE_TYPE_SEMAPHORE_CREATE_INFO, &ext};
        if (vkCreateSemaphore(V.dev, &sc, NULL, &slot->to_gl))
            return 0;
        sc.pNext = NULL;
        VkCommandBufferAllocateInfo ai = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_ALLOCATE_INFO, NULL, fg.pool,
                                          VK_COMMAND_BUFFER_LEVEL_PRIMARY, 1};
        if (vkCreateSemaphore(V.dev, &sc, NULL, &slot->to_vk) || vkCreateFence(V.dev, &fence, NULL, &slot->recycled) ||
            vkAllocateCommandBuffers(V.dev, &ai, &slot->release) || vkAllocateCommandBuffers(V.dev, &ai, &slot->acquire))
            return 0;
    }
    return !glGetError();
}
static void transfer(vkimg_t *im, uint32_t from, uint32_t to) {
    VkImageMemoryBarrier b = {VK_STRUCTURE_TYPE_IMAGE_MEMORY_BARRIER};
    b.image = im->img;
    b.subresourceRange = (VkImageSubresourceRange){VK_IMAGE_ASPECT_COLOR_BIT, 0, 1, 0, 1};
    b.srcQueueFamilyIndex = from;
    b.dstQueueFamilyIndex = to;
    b.oldLayout = im->layout;
    b.newLayout = VK_IMAGE_LAYOUT_GENERAL;
    b.srcAccessMask = (im->layout == VK_IMAGE_LAYOUT_UNDEFINED || from == VK_QUEUE_FAMILY_FOREIGN_EXT)
                          ? 0
                          : VK_ACCESS_MEMORY_WRITE_BIT | VK_ACCESS_MEMORY_READ_BIT;
    b.dstAccessMask = to == VK_QUEUE_FAMILY_FOREIGN_EXT ? 0 : VK_ACCESS_MEMORY_WRITE_BIT | VK_ACCESS_MEMORY_READ_BIT;
    vkCmdPipelineBarrier(fg.cmd, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, VK_PIPELINE_STAGE_ALL_COMMANDS_BIT, 0, 0, NULL, 0, NULL, 1, &b);
    im->layout = VK_IMAGE_LAYOUT_GENERAL;
}
static int begin(void) {
    if (vkResetCommandBuffer(fg.cmd, 0))
        return 0;
    VkCommandBufferBeginInfo b = {VK_STRUCTURE_TYPE_COMMAND_BUFFER_BEGIN_INFO, NULL, VK_COMMAND_BUFFER_USAGE_ONE_TIME_SUBMIT_BIT};
    return !vkBeginCommandBuffer(fg.cmd, &b);
}
static int submit(VkSemaphore wait, VkSemaphore signal, VkFence done) {
    if (vkEndCommandBuffer(fg.cmd))
        return 0;
    VkPipelineStageFlags stage = VK_PIPELINE_STAGE_ALL_COMMANDS_BIT;
    VkSubmitInfo si = {VK_STRUCTURE_TYPE_SUBMIT_INFO};
    si.commandBufferCount = 1;
    si.pCommandBuffers = &fg.cmd;
    if (wait) {
        si.waitSemaphoreCount = 1;
        si.pWaitSemaphores = &wait;
        si.pWaitDstStageMask = &stage;
    }
    if (signal) {
        si.signalSemaphoreCount = 1;
        si.pSignalSemaphores = &signal;
    }
    pthread_mutex_lock(&g_vk_queue_mu);
    VkResult r = vkQueueSubmit(V.q, 1, &si, done);
    pthread_mutex_unlock(&g_vk_queue_mu);
    return r == VK_SUCCESS;
}
static int wait_for_vulkan(flight_t *s) {
    VkSemaphoreGetFdInfoKHR get = {VK_STRUCTURE_TYPE_SEMAPHORE_GET_FD_INFO_KHR, NULL, s->to_gl,
                                   VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_SYNC_FD_BIT};
    int fd = -1;
    if (fg.export_fd(V.dev, &get, &fd))
        return 0;
    if (fd < 0)
        return 1;
    EGLint attr[] = {EGL_SYNC_NATIVE_FENCE_FD_ANDROID, fd, EGL_NONE};
    EGLSyncKHR sync = fg.create_sync(fg.display, EGL_SYNC_NATIVE_FENCE_ANDROID, attr);
    if (!sync) {
        close(fd);
        return 0;
    }
    int ok = fg.wait_sync(fg.display, sync, 0);
    fg.destroy_sync(fg.display, sync);
    return ok;
}
static int signal_vulkan(flight_t *s) {
    EGLSyncKHR sync = fg.create_sync(fg.display, EGL_SYNC_NATIVE_FENCE_ANDROID, NULL);
    if (!sync)
        return 0;
    glFlush();
    int fd = fg.dup_fd(fg.display, sync);
    fg.destroy_sync(fg.display, sync);
    if (fd < 0)
        return 0;
    VkImportSemaphoreFdInfoKHR imp = {
        VK_STRUCTURE_TYPE_IMPORT_SEMAPHORE_FD_INFO_KHR, NULL, s->to_vk, VK_SEMAPHORE_IMPORT_TEMPORARY_BIT,
        VK_EXTERNAL_SEMAPHORE_HANDLE_TYPE_SYNC_FD_BIT,  fd};
    if (fg.import_fd(V.dev, &imp)) {
        close(fd);
        return 0;
    }
    return 1;
}
static int process(vkimg_t *src) {
    shared_t *current = &fg.input[fg.index], *previous = &fg.input[1 - fg.index];
    flight_t *slot = &fg.slots[fg.slot++ % 3];
    if (vkWaitForFences(V.dev, 1, &slot->recycled, VK_TRUE, 1000000000ull) != VK_SUCCESS)
        return 0;
    fg.cmd = slot->release;
    if (!begin())
        return 0;
    vk_img_barrier_all(fg.cmd);
    transfer(current->im, VK_QUEUE_FAMILY_IGNORED, VK_QUEUE_FAMILY_IGNORED);
    VkImageBlit blit = {0};
    blit.srcSubresource = blit.dstSubresource = (VkImageSubresourceLayers){VK_IMAGE_ASPECT_COLOR_BIT, 0, 0, 1};
    blit.srcOffsets[1] = blit.dstOffsets[1] = (VkOffset3D){fg.w, fg.h, 1};
    vkCmdBlitImage(fg.cmd, src->img, VK_IMAGE_LAYOUT_GENERAL, current->im->img, VK_IMAGE_LAYOUT_GENERAL, 1, &blit, VK_FILTER_NEAREST);
    transfer(current->im, V.qf, VK_QUEUE_FAMILY_FOREIGN_EXT);
    if (fg.output.im->layout == VK_IMAGE_LAYOUT_UNDEFINED)
        transfer(fg.output.im, VK_QUEUE_FAMILY_IGNORED, VK_QUEUE_FAMILY_IGNORED);
    transfer(fg.output.im, V.qf, VK_QUEUE_FAMILY_FOREIGN_EXT);
    if (!submit(VK_NULL_HANDLE, slot->to_gl, VK_NULL_HANDLE) || !wait_for_vulkan(slot))
        return 0;
    int ok = afg_process(&fg.filter, previous->tex, current->tex, fg.output.tex) >= 0;
    if (!signal_vulkan(slot))
        return 0;
    fg.cmd = slot->acquire;
    if (!begin())
        return 0;
    // The other input was left with GLES on the preceding iteration. Return it
    // even after a history reset; the next release command will overwrite it.
    if (previous->im->layout != VK_IMAGE_LAYOUT_UNDEFINED)
        transfer(previous->im, VK_QUEUE_FAMILY_FOREIGN_EXT, V.qf);
    transfer(fg.output.im, VK_QUEUE_FAMILY_FOREIGN_EXT, V.qf);
    if (vkResetFences(V.dev, 1, &slot->recycled))
        return 0;
    return submit(slot->to_vk, VK_NULL_HANDLE, slot->recycled) && ok && !glGetError();
}
// A size change is rare. Retire the shared allocations only after both APIs
// are done with them, including the last swapchain blit of the generated image.
static void release_resources(void) {
    if (fg.context && eglMakeCurrent(fg.display, fg.surface, fg.surface, fg.context))
        glFinish();
    pthread_mutex_lock(&g_vk_queue_mu);
    vkQueueWaitIdle(V.q);
    pthread_mutex_unlock(&g_vk_queue_mu);
    PFN_vkDestroyCommandPool destroy_pool = (void *)vkGetDeviceProcAddr(V.dev, "vkDestroyCommandPool");
    PFN_vkDestroySemaphore destroy_sem = (void *)vkGetDeviceProcAddr(V.dev, "vkDestroySemaphore");
    for (unsigned i = 0; i < 3; i++) {
        flight_t *slot = &fg.slots[i];
        if (slot->recycled)
            vkDestroyFence(V.dev, slot->recycled, NULL);
        if (slot->to_gl)
            destroy_sem(V.dev, slot->to_gl, NULL);
        if (slot->to_vk)
            destroy_sem(V.dev, slot->to_vk, NULL);
    }
    if (fg.pool)
        destroy_pool(V.dev, fg.pool, NULL);
    shared_t *shared[] = {&fg.input[0], &fg.input[1], &fg.output};
    for (unsigned i = 0; i < 3; i++) {
        shared_t *s = shared[i];
        if (s->egl)
            fg.destroy_image(fg.display, s->egl);
        if (s->im) {
            if (s->im->full)
                vkDestroyImageView(V.dev, s->im->full, NULL);
            vkDestroyImage(V.dev, s->im->img, NULL);
            vkFreeMemory(V.dev, s->im->mem, NULL);
            free(s->im);
        }
    }
    if (fg.display) {
        eglMakeCurrent(fg.display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        if (fg.context)
            eglDestroyContext(fg.display, fg.context);
        if (fg.surface)
            eglDestroySurface(fg.display, fg.surface);
    }
    memset(&fg, 0, sizeof fg);
}
void qcom_framegen_reset(void) { fg.history = 0; afg_reset(&fg.filter); }
int qcom_framegen_supported(const vkimg_t *src) {
    return V.has_qcom_interop && !fg.failed && src->samples == 1 && src->layers == 1 &&
           src->d == 1 && src->layout == VK_IMAGE_LAYOUT_GENERAL;
}
vkimg_t *qcom_framegen(vkimg_t *src) {
    EGLDisplay old = eglGetCurrentDisplay();
    EGLContext ctx = eglGetCurrentContext();
    EGLSurface rd = eglGetCurrentSurface(EGL_READ), wr = eglGetCurrentSurface(EGL_DRAW);
    if (fg.initialized && ((unsigned)fg.w != src->w || (unsigned)fg.h != src->h))
        release_resources();
    int ok = fg.initialized ? eglMakeCurrent(fg.display, fg.surface, fg.surface, fg.context) : setup(src->w, src->h);
    if (ok && !fg.initialized)
        VKLOG("[framegen] QCOM motion estimation %ux%u, %dx%d blocks, scale=%d", src->w, src->h, fg.filter.bx, fg.filter.by, fg.filter.scale);
    fg.initialized = ok;
    if (ok)
        ok = process(src);
    if (!ok)
        release_resources();
    if (old)
        eglMakeCurrent(old, wr, rd, ctx);
    else if (fg.display)
        eglMakeCurrent(fg.display, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
    if (!ok) {
        fg.failed = 1;
        VKLOG("[framegen] initialization or frame transfer failed, resuming ordinary presentation");
        return NULL;
    }
    vkimg_t *result = fg.history ? fg.output.im : NULL;
    fg.history = 1;
    fg.index ^= 1;
    return result;
}
