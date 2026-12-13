/* ge2d_filltest.c — verify 1x1 -> WxH upscale = solid fill + measure latency
 * usage: ge2d_filltest <dev> <w> <h> [iters] */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <errno.h>
#include <unistd.h>
#include <time.h>
#include <poll.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/videodev2.h>

static int xioctl(int fd, unsigned long req, void *arg)
{
    int r;
    do { r = ioctl(fd, req, arg); } while (r == -1 && errno == EINTR);
    if (r == -1) { fprintf(stderr, "ioctl req=0x%x: %m\n", (unsigned)req); exit(1); }
    return r;
}
static double now(void){ struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t); return t.tv_sec+t.tv_nsec/1e9; }

int main(int argc, char **argv)
{
    if (argc < 4) { fprintf(stderr, "usage: %s dev w h [iters]\n", argv[0]); return 2; }
    const char *dev = argv[1];
    int W = atoi(argv[2]), H = atoi(argv[3]);
    int iters = argc > 4 ? atoi(argv[4]) : 100;
    int fd = open(dev, O_RDWR);
    if (fd < 0) { perror("open"); return 1; }

    struct v4l2_format f; memset(&f, 0, sizeof f);
    f.type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
    f.fmt.pix.pixelformat = V4L2_PIX_FMT_XRGB32;
    f.fmt.pix.width = 1; f.fmt.pix.height = 1;
    xioctl(fd, VIDIOC_S_FMT, &f);
    printf("OUTPUT set: %ux%u sizeimage=%u\n", f.fmt.pix.width, f.fmt.pix.height, f.fmt.pix.sizeimage);

    memset(&f, 0, sizeof f);
    f.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    f.fmt.pix.pixelformat = V4L2_PIX_FMT_XRGB32;
    f.fmt.pix.width = W; f.fmt.pix.height = H;
    xioctl(fd, VIDIOC_S_FMT, &f);
    printf("CAPTURE set: %ux%u sizeimage=%u stride=%u\n", f.fmt.pix.width, f.fmt.pix.height,
           f.fmt.pix.sizeimage, f.fmt.pix.bytesperline);

    struct v4l2_requestbuffers rb;
    memset(&rb, 0, sizeof rb); rb.count = 1; rb.type = V4L2_BUF_TYPE_VIDEO_OUTPUT; rb.memory = V4L2_MEMORY_MMAP;
    xioctl(fd, VIDIOC_REQBUFS, &rb);
    void *obase;
    { struct v4l2_buffer b; memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_OUTPUT; b.memory=V4L2_MEMORY_MMAP; b.index=0;
      xioctl(fd, VIDIOC_QUERYBUF, &b);
      obase = mmap(0, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
    }
    memset(&rb, 0, sizeof rb); rb.count = 1; rb.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; rb.memory = V4L2_MEMORY_MMAP;
    xioctl(fd, VIDIOC_REQBUFS, &rb);
    void *cbase; size_t clen;
    { struct v4l2_buffer b; memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory=V4L2_MEMORY_MMAP; b.index=0;
      xioctl(fd, VIDIOC_QUERYBUF, &b); clen=b.length;
      cbase = mmap(0, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
    }

    unsigned color = 0x00FF8040;
    memcpy(obase, &color, 4);

    struct v4l2_buffer b;
    double t0 = now();
    for (int i = 0; i < iters; i++) {
        memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_OUTPUT; b.memory=V4L2_MEMORY_MMAP; b.index=0; b.bytesused=4;
        xioctl(fd, VIDIOC_QBUF, &b);
        memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory=V4L2_MEMORY_MMAP; b.index=0;
        xioctl(fd, VIDIOC_QBUF, &b);
        int type_o = V4L2_BUF_TYPE_VIDEO_OUTPUT, type_c = V4L2_BUF_TYPE_VIDEO_CAPTURE;
        xioctl(fd, VIDIOC_STREAMON, &type_o);
        xioctl(fd, VIDIOC_STREAMON, &type_c);
        struct pollfd pf = { .fd = fd, .events = POLLIN };
        int pr = poll(&pf, 1, 1000);
        if (pr <= 0) { fprintf(stderr, "poll timeout iter %d\n", i); return 1; }
        memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory=V4L2_MEMORY_MMAP;
        xioctl(fd, VIDIOC_DQBUF, &b);
        memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_OUTPUT; b.memory=V4L2_MEMORY_MMAP;
        xioctl(fd, VIDIOC_DQBUF, &b);
        xioctl(fd, VIDIOC_STREAMOFF, &type_c);
        xioctl(fd, VIDIOC_STREAMOFF, &type_o);
    }
    double dt = now() - t0;

    /* verify uniformity */
    unsigned *px = cbase; size_t words = clen/4, bad = 0;
    for (size_t k = 0; k < words; k++) if (px[k] != color) bad++;
    printf("iters=%d total=%.3fs per_op_us=%.0f  pixels=%zu mismatched=%zu -> %s\n",
           iters, dt, dt/iters*1e6, words, bad, bad ? "FAIL" : "PASS");
    return bad != 0;
}
