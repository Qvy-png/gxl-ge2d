// ge2d_smoke.c — minimal V4L2 M2M test for meson-ge2d: copy/rotate/flip/crop RGB32
// usage: ge2d_smoke <dev> <in.rgb> <out.rgb> <w> <h> [ctrl...] [late:ctrl...]
//        [crop=l,t,w,h] [compose=l,t,w,h]
// bare ctrls are set BEFORE formats; late: ctrls AFTER capture S_FMT (G3c bug repro)
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <fcntl.h>
#include <errno.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/videodev2.h>

static int xioctl(int fd, unsigned long req, void *arg)
{
	int r;
	do { r = ioctl(fd, req, arg); } while (r == -1 && errno == EINTR);
	if (r == -1) { perror("ioctl"); exit(1); }
	return r;
}

static struct buf { void *start; size_t len; } ob[8], cb[8];
static int crop_l, crop_t, crop_w, crop_h, has_crop;
static int comp_l, comp_t, comp_w, comp_h, has_comp;

static int set_ctrl(int fd, const char *a)
{
	struct v4l2_control c;
	if (!strcmp(a, "rot90")) { c.id = V4L2_CID_ROTATE; c.value = 90; }
	else if (!strcmp(a, "rot180")) { c.id = V4L2_CID_ROTATE; c.value = 180; }
	else if (!strcmp(a, "rot270")) { c.id = V4L2_CID_ROTATE; c.value = 270; }
	else if (!strcmp(a, "rot0")) { c.id = V4L2_CID_ROTATE; c.value = 0; }
	else if (!strcmp(a, "hf")) { c.id = V4L2_CID_HFLIP; c.value = 1; }
	else if (!strcmp(a, "nof")) { c.id = V4L2_CID_HFLIP; c.value = 0; }
	else if (!strcmp(a, "vf")) { c.id = V4L2_CID_VFLIP; c.value = 1; }
	else if (!strcmp(a, "nvf")) { c.id = V4L2_CID_VFLIP; c.value = 0; }
	else return 1;
	xioctl(fd, VIDIOC_S_CTRL, &c);
	printf("ctrl %s set\n", a);
	return 0;
}

static void set_sel(int fd, enum v4l2_buf_type type, unsigned target,
                    int l, int t, int w, int h)
{
	struct v4l2_selection s;
	memset(&s, 0, sizeof s);
	s.type = type; s.target = target;
	s.r.left = l; s.r.top = t; s.r.width = w; s.r.height = h;
	xioctl(fd, VIDIOC_S_SELECTION, &s);
	printf("sel type=%d rect %d,%d %dx%d set\n", type, l, t, w, h);
}

static void show_fmt(int fd, enum v4l2_buf_type type, const char *tag)
{
	struct v4l2_format f;
	memset(&f, 0, sizeof f);
	f.type = type;
	xioctl(fd, VIDIOC_G_FMT, &f);
	printf("%s: %dx%d bpl=%u sizeimage=%u\n", tag,
	       f.fmt.pix.width, f.fmt.pix.height,
	       f.fmt.pix.bytesperline, f.fmt.pix.sizeimage);
}

int main(int argc, char **argv)
{
	const char *dev = argv[1], *inf = argv[2], *outf = argv[3];
	int w = atoi(argv[4]), h = atoi(argv[5]);
	int nbufs = 4, i, nlate = 0;
	const char *late[8];
	struct v4l2_format f;
	struct v4l2_requestbuffers rq;
	struct v4l2_buffer b;
	int fd = open(dev, O_RDWR);
	int in_nv12 = 0;
	size_t sz = (size_t)w * h * 4;
	FILE *fp;

	for (i = 6; i < argc; i++) {
		const char *a = argv[i];
		if (!strncmp(a, "late:", 5)) { late[nlate++] = a + 5; continue; }
		if (!strcmp(a, "probeonly")) continue;
		if (!strcmp(a, "infmt=nv12")) { in_nv12 = 1; sz = (size_t)w * h * 3 / 2; continue; }
		if (!strncmp(a, "crop=", 5)) {
			int l, t, cw, ch;
			if (sscanf(a + 5, "%d,%d,%d,%d", &l, &t, &cw, &ch) != 4) return 2;
			crop_l = l; crop_t = t; crop_w = cw; crop_h = ch;
			has_crop = 1; continue;
		}
		if (!strncmp(a, "compose=", 8)) {
			int l, t, cw, ch;
			if (sscanf(a + 8, "%d,%d,%d,%d", &l, &t, &cw, &ch) != 4) return 2;
			comp_l = l; comp_t = t; comp_w = cw; comp_h = ch;
			has_comp = 1; continue;
		}
		if (set_ctrl(fd, a)) { fprintf(stderr, "bad ctrl %s\n", a); return 2; }
	}

	memset(&f, 0, sizeof f);
	f.type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
	f.fmt.pix.width = w; f.fmt.pix.height = h;
	f.fmt.pix.pixelformat = in_nv12 ? V4L2_PIX_FMT_NV12 : V4L2_PIX_FMT_RGB32;
	f.fmt.pix.field = V4L2_FIELD_NONE;
	xioctl(fd, VIDIOC_S_FMT, &f);
	printf("OUT fmt: %dx%d fourcc=%.4s bpl=%u sizeimage=%u\n",
	       f.fmt.pix.width, f.fmt.pix.height,
	       (char *)&f.fmt.pix.pixelformat, f.fmt.pix.bytesperline,
	       f.fmt.pix.sizeimage);
	memset(&f, 0, sizeof f);
	f.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	f.fmt.pix.width = w; f.fmt.pix.height = h;
	f.fmt.pix.pixelformat = V4L2_PIX_FMT_RGB32;
	f.fmt.pix.field = V4L2_FIELD_NONE;
	xioctl(fd, VIDIOC_S_FMT, &f);
	printf("CAP fmt: %dx%d fourcc=%.4s bpl=%u sizeimage=%u\n",
	       f.fmt.pix.width, f.fmt.pix.height,
	       (char *)&f.fmt.pix.pixelformat, f.fmt.pix.bytesperline,
	       f.fmt.pix.sizeimage);

	/* G3c: selections and late controls are applied AFTER both S_FMT */
	if (has_crop)
		set_sel(fd, V4L2_BUF_TYPE_VIDEO_OUTPUT, V4L2_SEL_TGT_CROP,
			crop_l, crop_t, crop_w, crop_h);
	if (has_comp)
		set_sel(fd, V4L2_BUF_TYPE_VIDEO_CAPTURE, V4L2_SEL_TGT_COMPOSE,
			comp_l, comp_t, comp_w, comp_h);
	for (i = 0; i < nlate; i++)
		set_ctrl(fd, late[i]);
	if (nlate || has_crop || has_comp) {
		show_fmt(fd, V4L2_BUF_TYPE_VIDEO_OUTPUT, "OUT fmt after");
		show_fmt(fd, V4L2_BUF_TYPE_VIDEO_CAPTURE, "CAP fmt after");
	}
	for (i = 6; i < argc; i++)
		if (!strcmp(argv[i], "probeonly")) { printf("DONE\n"); return 0; }

	memset(&rq, 0, sizeof rq);
	rq.count = nbufs; rq.memory = V4L2_MEMORY_MMAP;
	rq.type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
	xioctl(fd, VIDIOC_REQBUFS, &rq);
	rq.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
	xioctl(fd, VIDIOC_REQBUFS, &rq);

	for (i = 0; i < nbufs; i++) {
		memset(&b, 0, sizeof b);
		b.index = i; b.memory = V4L2_MEMORY_MMAP;
		b.type = V4L2_BUF_TYPE_VIDEO_OUTPUT;
		xioctl(fd, VIDIOC_QUERYBUF, &b);
		ob[i].len = b.length;
		ob[i].start = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
		b.type = V4L2_BUF_TYPE_VIDEO_CAPTURE;
		xioctl(fd, VIDIOC_QUERYBUF, &b);
		if (i == 0)
			printf("CAP buf0 len=%u\n", b.length);
		cb[i].len = b.length;
		cb[i].start = mmap(NULL, b.length, PROT_READ | PROT_WRITE, MAP_SHARED, fd, b.m.offset);
	}

	fp = fopen(inf, "rb");
	if (!fp) { perror("open in"); return 1; }
	for (i = 0; i < nbufs; i++) {
		size_t rd;
		struct v4l2_buffer q;
		fseek(fp, 0, SEEK_SET);
		rd = fread(ob[i].start, 1, ob[i].len, fp);
		memset(&q, 0, sizeof q);
		q.type = V4L2_BUF_TYPE_VIDEO_OUTPUT; q.memory = V4L2_MEMORY_MMAP;
		q.index = i; q.bytesused = rd ? rd : ob[i].len;
		xioctl(fd, VIDIOC_QBUF, &q);
	}
	fclose(fp);
	for (i = 0; i < nbufs; i++) {
		struct v4l2_buffer q;
		memset(&q, 0, sizeof q);
		q.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; q.memory = V4L2_MEMORY_MMAP;
		q.index = i;
		xioctl(fd, VIDIOC_QBUF, &q);
	}
	{
		enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_OUTPUT;
		xioctl(fd, VIDIOC_STREAMON, &t);
		t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
		xioctl(fd, VIDIOC_STREAMON, &t);
	}

	fp = fopen(outf, "wb");
	for (i = 0; i < nbufs; i++) {
		struct v4l2_buffer q;
		memset(&q, 0, sizeof q);
		q.type = V4L2_BUF_TYPE_VIDEO_CAPTURE; q.memory = V4L2_MEMORY_MMAP;
		xioctl(fd, VIDIOC_DQBUF, &q);
		if (q.flags & V4L2_BUF_FLAG_ERROR) { printf("BUF %d ERROR flag!\n", i); continue; }
		fwrite(cb[q.index].start, 1, q.bytesused ? q.bytesused : sz, fp);
		printf("frame %d: %u bytes\n", i, q.bytesused);
	}
	fclose(fp);
	{
		enum v4l2_buf_type t = V4L2_BUF_TYPE_VIDEO_CAPTURE;
		xioctl(fd, VIDIOC_STREAMOFF, &t);
		t = V4L2_BUF_TYPE_VIDEO_OUTPUT;
		xioctl(fd, VIDIOC_STREAMOFF, &t);
	}
	printf("DONE\n");
	return 0;
}
