// ge2d_bench.c — G6 throughput benchmark for meson-ge2d on GXL (single-planar API)
// usage: ge2d_bench <dev> <op> <w> <h> <frames> [iters]
//   op: copy rot90 rot180 rot270 hf vf crop down2 up2 nv12 nv12crop memcpy
//   crop   = crop center half -> half-size dst
//   down2  = full src -> half dst (2x downscale), up2 = half src -> full dst
//   memcpy = CPU reference (no device)
// prints one TSV line: op w h frames wall_s fps MBps cpu_pct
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
	if (r == -1) { fprintf(stderr, "ioctl nr=%d dir=%d req=0x%x: %m\n",
			  _IOC_NR(req), _IOC_DIR(req), req); exit(1); }
	return r;
}

static double now_s(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec + ts.tv_nsec / 1e9;
}

static unsigned long long cpu_jiffies(void)
{
	FILE *f = fopen("/proc/stat", "r");
	char line[256];
	unsigned long long u, n, s, i, w, irq, sirq, st, tot = 0;
	if (!f) return 0;
	if (fgets(line, sizeof line, f)) {
		if (sscanf(line, "cpu %llu %llu %llu %llu %llu %llu %llu %llu",
			   &u, &n, &s, &i, &w, &irq, &sirq, &st) >= 4)
			tot = u + n + s + i + w + irq + sirq + st;
	}
	fclose(f);
	return tot;
}

#define NBUF 4
static int is_nv12;
static enum v4l2_buf_type TY_OUT = V4L2_BUF_TYPE_VIDEO_OUTPUT;
static enum v4l2_buf_type TY_CAP = V4L2_BUF_TYPE_VIDEO_CAPTURE;

static size_t frame_bytes(int w, int h)
{
	return is_nv12 ? (size_t)w * h * 3 / 2 : (size_t)w * h * 4;
}

int main(int argc, char **argv)
{
	const char *dev, *op;
	int w, h, frames, iter = 1, fd, i;
	unsigned outw, outh, capw, caph;
	unsigned fourcc = V4L2_PIX_FMT_RGB32;
	struct v4l2_format f;
	struct v4l2_requestbuffers rq;
	struct v4l2_buffer b;
	struct v4l2_selection sel;
	struct v4l2_control ctl;
	double t0, t1, wall;
	unsigned long hz = sysconf(_SC_CLK_TCK);
	unsigned long long tick0, tick1;
	double mbps;

	if (argc < 6) { fprintf(stderr, "usage: %s dev op w h frames [iters]\n", argv[0]); return 2; }
	dev = argv[1]; op = argv[2]; w = atoi(argv[3]); h = atoi(argv[4]);
	frames = atoi(argv[5]); if (argc > 6) iter = atoi(argv[6]);
	outw = capw = w; outh = caph = h;

	if (!strcmp(op, "memcpy")) {
		size_t sz = (size_t)w * h * 4;
		char *a = malloc(sz), *bb = malloc(sz);
		int it; volatile char sink = 0;
		double rate = 0, cpu_pct = 0;
		memset(a, 0x5a, sz);
		unsigned long long j0 = cpu_jiffies();
		t0 = now_s();
		for (it = 0; it < iter; it++)
			for (i = 0; i < frames; i++) memcpy(bb, a, sz);
		t1 = now_s();
		sink = bb[0] + bb[sz - 1];
		unsigned long long j1 = cpu_jiffies();
		rate = sz * 2.0 * (double)frames * iter / (t1 - t0) / 1e6;
		cpu_pct = (double)(j1 - j0) / (4.0 * hz) / (t1 - t0) * 100.0;
		printf("memcpy	%d	%d	%d	%.3f	%.1f	%.1f	%.1f\n", w, h, frames,
		       t1 - t0, frames * (double)iter / (t1 - t0), rate, cpu_pct);
		return 0;
	}

	if (!strcmp(op, "nv12") || !strcmp(op, "nv12crop")) {
		fourcc = V4L2_PIX_FMT_NV12; is_nv12 = 1;
	}
	if (!strcmp(op, "rot90") || !strcmp(op, "rot270")) { capw = h; caph = w; }
	if (!strcmp(op, "crop") || !strcmp(op, "down2")) { capw = w / 2; caph = h / 2; }
	if (!strcmp(op, "up2")) { outw = w / 2; outh = h / 2; }

	fd = open(dev, O_RDWR | O_NONBLOCK);
	if (fd < 0) { perror("open"); return 1; }

	fprintf(stderr, "stage: s_fmt_out\n");
	memset(&f, 0, sizeof f);
	f.type = TY_OUT;
	f.fmt.pix.width = outw; f.fmt.pix.height = outh;
	f.fmt.pix.pixelformat = fourcc;
	f.fmt.pix.field = V4L2_FIELD_NONE;
	xioctl(fd, VIDIOC_S_FMT, &f);
	outw = f.fmt.pix.width; outh = f.fmt.pix.height;

	fprintf(stderr, "stage: s_fmt_cap\n");
	memset(&f, 0, sizeof f);
	f.type = TY_CAP;
	f.fmt.pix.width = capw; f.fmt.pix.height = caph;
	f.fmt.pix.pixelformat = fourcc;
	f.fmt.pix.field = V4L2_FIELD_NONE;
	xioctl(fd, VIDIOC_S_FMT, &f);
	capw = f.fmt.pix.width; caph = f.fmt.pix.height;

	if (!strcmp(op, "crop") || !strcmp(op, "nv12crop")) {
		memset(&sel, 0, sizeof sel);
		sel.type = TY_OUT; sel.target = V4L2_SEL_TGT_CROP;
		sel.r.left = w / 4; sel.r.top = h / 4;
		sel.r.width = w / 2; sel.r.height = h / 2;
		xioctl(fd, VIDIOC_S_SELECTION, &sel);
		memset(&sel, 0, sizeof sel);
		sel.type = TY_CAP; sel.target = V4L2_SEL_TGT_COMPOSE;
		sel.r.width = w / 2; sel.r.height = h / 2;
		xioctl(fd, VIDIOC_S_SELECTION, &sel);
	}
	if (!strcmp(op, "down2") || !strcmp(op, "up2")) {
		memset(&sel, 0, sizeof sel);
		sel.type = TY_CAP; sel.target = V4L2_SEL_TGT_COMPOSE;
		sel.r.width = capw; sel.r.height = caph;
		xioctl(fd, VIDIOC_S_SELECTION, &sel);
	}
	if (!strcmp(op, "rot90") || !strcmp(op, "rot180") || !strcmp(op, "rot270")) {
		memset(&ctl, 0, sizeof ctl);
		ctl.id = V4L2_CID_ROTATE; ctl.value = atoi(op + 3);
		xioctl(fd, VIDIOC_S_CTRL, &ctl);
	}
	if (!strcmp(op, "hf") || !strcmp(op, "vf")) {
		memset(&ctl, 0, sizeof ctl);
		ctl.id = !strcmp(op, "hf") ? V4L2_CID_HFLIP : V4L2_CID_VFLIP;
		ctl.value = 1;
		xioctl(fd, VIDIOC_S_CTRL, &ctl);
	}

	fprintf(stderr, "stage: reqbufs\n");
	memset(&rq, 0, sizeof rq);
	rq.count = NBUF; rq.type = TY_OUT; rq.memory = V4L2_MEMORY_MMAP;
	xioctl(fd, VIDIOC_REQBUFS, &rq);
	int nout = rq.count;
	memset(&rq, 0, sizeof rq);
	rq.count = NBUF; rq.type = TY_CAP; rq.memory = V4L2_MEMORY_MMAP;
	xioctl(fd, VIDIOC_REQBUFS, &rq);
	int ncap = rq.count;

	size_t osz = frame_bytes(outw, outh), csz = frame_bytes(capw, caph);
	for (i = 0; i < nout; i++) {
		memset(&b, 0, sizeof b);
		b.type = TY_OUT; b.memory = V4L2_MEMORY_MMAP; b.index = i;
		xioctl(fd, VIDIOC_QUERYBUF, &b);
		unsigned char *p = mmap(NULL, b.length, PROT_READ | PROT_WRITE,
					MAP_SHARED, fd, b.m.offset);
		if (p == MAP_FAILED) { perror("mmap out"); return 1; }
		for (size_t k = 0; k < osz && k < b.length; k++)
			p[k] = (unsigned char)(k * 7 + i);
	}
	for (i = 0; i < ncap; i++) {
		memset(&b, 0, sizeof b);
		b.type = TY_CAP; b.memory = V4L2_MEMORY_MMAP; b.index = i;
		xioctl(fd, VIDIOC_QUERYBUF, &b);
		if (mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED,
			 fd, b.m.offset) == MAP_FAILED) { perror("mmap cap"); return 1; }
	}

	for (i = 0; i < ncap; i++) {
		memset(&b, 0, sizeof b);
		b.type = TY_CAP; b.memory = V4L2_MEMORY_MMAP; b.index = i;
		xioctl(fd, VIDIOC_QBUF, &b);
	}
	int queued = nout < frames ? nout : frames;
	for (i = 0; i < queued; i++) {
		memset(&b, 0, sizeof b);
		b.type = TY_OUT; b.memory = V4L2_MEMORY_MMAP; b.index = i;
		b.bytesused = osz;
		xioctl(fd, VIDIOC_QBUF, &b);
	}
	fprintf(stderr, "stage: streamon\n");
	xioctl(fd, VIDIOC_STREAMON, &TY_OUT);
	xioctl(fd, VIDIOC_STREAMON, &TY_CAP);

	tick0 = cpu_jiffies();
	t0 = now_s();

	int done = 0;
	while (done < frames) {
		struct pollfd pfd = { .fd = fd, .events = POLLIN };
		if (poll(&pfd, 1, 5000) <= 0) { fprintf(stderr, "poll timeout\n"); return 4; }
		memset(&b, 0, sizeof b);
		b.type = TY_CAP; b.memory = V4L2_MEMORY_MMAP;
		xioctl(fd, VIDIOC_DQBUF, &b);
		if (b.flags & V4L2_BUF_FLAG_ERROR) { fprintf(stderr, "ERROR buf\n"); return 3; }
		done++;
		int cidx = b.index;
		memset(&b, 0, sizeof b);
		b.type = TY_CAP; b.memory = V4L2_MEMORY_MMAP; b.index = cidx;
		xioctl(fd, VIDIOC_QBUF, &b);
		if (queued < frames) {
			struct pollfd po = { .fd = fd, .events = POLLIN };
			if (poll(&po, 1, 5000) <= 0) { fprintf(stderr, "out poll timeout\n"); return 5; }
			memset(&b, 0, sizeof b);
			b.type = TY_OUT; b.memory = V4L2_MEMORY_MMAP;
			xioctl(fd, VIDIOC_DQBUF, &b);
			b.bytesused = osz;
			xioctl(fd, VIDIOC_QBUF, &b);
			queued++;
		}
	}

	t1 = now_s();
	tick1 = cpu_jiffies();
	wall = t1 - t0;

	mbps = (osz + csz) * (double)frames / wall / 1e6;
	{
		double cpu_pct = hz > 0 && wall > 0 ?
			(double)(tick1 - tick0) / (4.0 * hz) / wall * 100.0 : 0;
		printf("%s\t%d\t%d\t%d\t%.3f\t%.1f\t%.1f\t%.1f\n",
		       op, w, h, frames, wall, frames / wall, mbps, cpu_pct);
	}
	return 0;
}
