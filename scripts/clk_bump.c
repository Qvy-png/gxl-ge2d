// clk_bump.c — EXPERIMENT: raise vapb (GE2D core clock) and report.
// usage: insmod vapb_hz=500000000   (0 = just print current)
#include <linux/module.h>
#include <linux/of.h>
#include <linux/of_clk.h>
#include <linux/io.h>
#include <linux/delay.h>
#include <linux/clk.h>

static unsigned long vapb_hz;
module_param(vapb_hz, ulong, 0644);
MODULE_PARM_DESC(vapb_hz, "target vapb rate in Hz (0=print only)");
static int to_vapb1;
module_param(to_vapb1, int, 0644);
MODULE_PARM_DESC(to_vapb1, "1 = vapb_1@500MHz, 2 = vapb_1 from fclk_div3 (667MHz)");

static int __init bump_init(void)
{
	struct device_node *np = of_find_compatible_node(NULL, NULL, "amlogic,gxl-ge2d");
	if (!np) np = of_find_compatible_node(NULL, NULL, "amlogic,axg-ge2d");
	struct clk *c;
	long r;
	if (!np) { pr_info("bump: no ge2d node\n"); return -ENODEV; }
	c = of_clk_get_by_name(np, "vapb");
	if (IS_ERR(c)) { pr_info("bump: no vapb clk\n"); return PTR_ERR(c); }
	pr_info("bump: vapb current=%lu\n", clk_get_rate(c));
	if (vapb_hz) {
		r = clk_set_rate(c, vapb_hz);
		pr_info("bump: set_rate(%lu)=%ld now=%lu\n",
			vapb_hz, r, clk_get_rate(c));
	}
	clk_put(c);
	if (to_vapb1) {
		void __iomem *hhi = ioremap(0xc883c1f4, 4);
		u32 v, after;
		if (!hhi) { pr_info("bump: ioremap fail\n"); return 0; }
		v = readl(hhi);
		writel(v | BIT(24), hhi);      /* 1) enable vapb_1 gate first */
		udelay(10);
		if (to_vapb1 == 2) {           /* vapb_1_sel -> fclk_div3 (667M) */
			u32 t = (v | BIT(24) | BIT(31) | BIT(25)) & ~BIT(26);
			writel(t, hhi);
		} else {
			writel(v | BIT(24) | BIT(31), hhi); /* mux vapb_sel -> vapb_1 */
		}
		after = readl(hhi);
		pr_info("bump: VAPBCLK_CNTL %08x -> %08x\n", v, after);
		iounmap(hhi);
	}
	return 0;
}
static void __exit bump_exit(void) { pr_info("bump: bye (rate left as-is)\n"); }
module_init(bump_init);
module_exit(bump_exit);
MODULE_LICENSE("GPL");
