/* ge2d_fill.c — verify CROP(1x1)->COMPOSE(WxH) upscale = solid fill + latency
 * model: dst[compose] = src[crop]; capture format mirrors output format dims.
 * usage: ge2d_fill <dev> <w> <h> [iters] */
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

    struct v4l2_format f;
    memset(&f, 0, sizeof f);
    f.type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
    f.fmt.pix.pixelformat = V4L2_PIX_FMT_RGBX32;
    f.fmt.pix.width = W; f.fmt.pix.height = H; f.fmt.pix.field = V4L2_FIELD_NONE;
    xioctl(fd, VIDIOC_S_FMT, &f);
    printf("OUTPUT: %ux%u sizeimage=%u\n", f.fmt.pix.width, f.fmt.pix.height, f.fmt.pix.sizeimage);

    memset(&f, 0, sizeof f);
    f.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    f.fmt.pix.pixelformat = V4L2_PIX_FMT_RGBX32;
    f.fmt.pix.width = W; f.fmt.pix.height = H; f.fmt.pix.field = V4L2_FIELD_NONE;
    xioctl(fd, VIDIOC_S_FMT, &f);
    printf("CAPTURE: %ux%u sizeimage=%u stride=%u\n", f.fmt.pix.width, f.fmt.pix.height,
           f.fmt.pix.sizeimage, f.fmt.pix.bytesperline);

    struct v4l2_selection sel;
    memset(&sel, 0, sizeof sel);
    sel.type = V4L2_BUF_TYPE_VIDEO_OUTPUT; sel.target = V4L2_SEL_TGT_CROP;
    sel.r.left = 0; sel.r.top = 0; sel.r.width = 64; sel.r.height = 64;
    xioctl(fd, VIDIOC_S_SELECTION, &sel);
    memset(&sel, 0, sizeof sel);
    sel.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; sel.target = V4L2_SEL_TGT_COMPOSE;
    sel.r.left = 0; sel.r.top = 0; sel.r.width = W; sel.r.height = H;
    xioctl(fd, VIDIOC_S_SELECTION, &sel);

    struct v4l2_requestbuffers rb; struct v4l2_buffer b;
    void *obase, *cbase; size_t clen;
    memset(&rb, 0, sizeof rb); rb.count = 1; rb.type = V4L2_BUF_TYPE_VIDEO_OUTPUT; rb.memory = V4L2_MEMORY_MMAP;
    xioctl(fd, VIDIOC_REQBUFS, &rb);
    memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_OUTPUT; b.memory=V4L2_MEMORY_MMAP; b.index=0;
    xioctl(fd, VIDIOC_QUERYBUF, &b);
    obase = mmap(0, b.length, PROT_READ|PROT_WRITE, MAP_SHARED, fd, b.m.offset);

    memset(&rb, 0, sizeof rb); rb.count = 1; rb.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; rb.memory = V4L2_MEMORY_MMAP;
    xioctl(fd, VIDIOC_REQBUFS, &rb);
    memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory=V4L2_MEMORY_MMAP; b.index=0;
    xioctl(fd, VIDIOC_QUERYBUF, &b); clen = b.length;
    cbase = mmap(0, b.length, PROT_READ|PROT_WRITE, MAP_SHARED, fd, b.m.offset);

    unsigned color = (argc>5)? (unsigned)strtoul(argv[5],0,16) : 0x00FF80FF;
    { unsigned *o = obase; unsigned tw = color | 0xFF000000; for (int yy=0; yy<64; yy++) for (int xx=0; xx<64; xx++) o[yy*W+xx] = tw; }

    double t0 = now();
    int to = V4L2_BUF_TYPE_VIDEO_OUTPUT, tc = V4L2_BUF_TYPE_VIDEO_CAPTURE;
    /* smoke lifecycle: streamon once; set selections per job before QBUF */
    for (int i = 0; i < iters; i++) {
        struct v4l2_selection s2;
        memset(&s2, 0, sizeof s2);
        s2.type = V4L2_BUF_TYPE_VIDEO_OUTPUT; s2.target = V4L2_SEL_TGT_CROP;
        s2.r.left = 0; s2.r.top = 0; s2.r.width = 64; s2.r.height = 64;
        xioctl(fd, VIDIOC_S_SELECTION, &s2);
        memset(&s2, 0, sizeof s2);
        s2.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; s2.target = V4L2_SEL_TGT_COMPOSE;
        s2.r.left = 0; s2.r.top = 0; s2.r.width = (argc>6)?64:W; s2.r.height = (argc>6)?64:H;
        xioctl(fd, VIDIOC_S_SELECTION, &s2);
        memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_OUTPUT; b.memory=V4L2_MEMORY_MMAP; b.index=0;
        b.bytesused = (size_t)W*H*4;
        xioctl(fd, VIDIOC_QBUF, &b);
        memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory=V4L2_MEMORY_MMAP; b.index=0;
        xioctl(fd, VIDIOC_QBUF, &b);
        if (i == 0) { xioctl(fd, VIDIOC_STREAMON, &to); xioctl(fd, VIDIOC_STREAMON, &tc); }
        struct pollfd pf = { .fd = fd, .events = POLLIN };
        if (poll(&pf, 1, 1000) <= 0) { fprintf(stderr, "poll timeout iter %d\n", i); return 1; }
        memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_CAPTURE; b.memory=V4L2_MEMORY_MMAP;
        xioctl(fd, VIDIOC_DQBUF, &b);
        if (b.flags & V4L2_BUF_FLAG_ERROR) printf("iter %d: ERROR flag\n", i);
        memset(&b,0,sizeof b); b.type=V4L2_BUF_TYPE_VIDEO_OUTPUT; b.memory=V4L2_MEMORY_MMAP;
        xioctl(fd, VIDIOC_DQBUF, &b);
    }
    xioctl(fd, VIDIOC_STREAMOFF, &tc);
    xioctl(fd, VIDIOC_STREAMOFF, &to);
    double dt = now() - t0;

    unsigned *px = cbase; size_t words = clen/4, bad = 0;
    printf("DBG cap[0]=%08x cap[1]=%08x cap[W]=%08x cap[mid]=%08x | out[0]=%08x out[W]=%08x\n",
           px[0], px[1], px[W], px[(H/2)*W + W/2], ((unsigned*)obase)[0], ((unsigned*)obase)[W]);
    unsigned v = px[0]; size_t cnt0=0,cntv=0;
    for (size_t k=0;k<words;k++){ if(px[k]==0)cnt0++; if(px[k]==v)cntv++; }
    printf("DBG cap: zeros=%zu of %zu, uniform(%%08x)=%zu\n", cnt0, words, v, cntv);
    unsigned expect = color | 0xFF000000;
    for (size_t k = 0; k < words; k++) if (px[k] != expect) bad++;
    printf("iters=%d total=%.3fs per_op_us=%.0f  pixels=%zu mismatched=%zu -> %s\n",
           iters, dt, dt/iters*1e6, words, bad, bad ? "FAIL" : "PASS");
    return bad != 0;
}
