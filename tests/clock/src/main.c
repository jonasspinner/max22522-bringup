/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Tests of the clock control driver. They only see the state of the clock. To measure its
 * frequency, use tests/hardware/test_gpio.py with the same overlay.
 */

#include <zephyr/device.h>
#include <zephyr/drivers/clock_control.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/sys_io.h>
#include <zephyr/ztest.h>

#define CLK_CTRL DT_NODELABEL(clk_ctrl)
#define SOURCE   (DT_REG_ADDR(CLK_CTRL) + 0x04)
#define PLL_CFG  (DT_REG_ADDR(CLK_CTRL) + 0x08)
#define OPT      (DT_REG_ADDR(CLK_CTRL) + 0x0c)
#define STATUS   (DT_REG_ADDR(CLK_CTRL) + 0x30)

#define SOURCE_EXT_NOT_INT BIT(5)
#define SOURCE_MCU_CLK_DIV GENMASK(3, 0)
#define PLL_CFG_COMMIT     BIT(7)
#define PLL_CFG_RDIV_2     BIT(2)
#define PLL_CFG_OUT_SEL    BIT(0)
#define OPT_CLK_CTRL_EN    BIT(6)
#define STATUS_PLL_LOCK    BIT(2)

#define USE_PLL DT_SAME_NODE(DT_CLOCKS_CTLR(CLK_CTRL), DT_NODELABEL(clk_posc))

static const struct device *const clock = DEVICE_DT_GET(CLK_CTRL);

static void check_clock(void)
{
	uint32_t rate;

	zassert_ok(clock_control_get_rate(clock, NULL, &rate));
	zassert_equal(rate, DT_PROP(DT_NODELABEL(cpu0), clock_frequency));
	zassert_equal(rate, sys_clock_hw_cycles_per_sec());
	zassert_equal((sys_read32(STATUS) & STATUS_PLL_LOCK) != 0, USE_PLL);
	zassert_equal(sys_read32(PLL_CFG) & PLL_CFG_COMMIT, 0);
	zassert_equal(sys_read32(SOURCE) & SOURCE_MCU_CLK_DIV, DT_PROP(CLK_CTRL, clock_div) - 1);
}

/* The selected clock source and divider are active, and the reported rate matches */
ZTEST(clock, test_after_boot)
{
	zassert_true(device_is_ready(clock));
	zassert_equal(clock_control_get_status(clock, NULL), CLOCK_CONTROL_STATUS_ON);
	check_clock();
}

/* The clock cannot be turned off */
ZTEST(clock, test_on_off)
{
	zassert_ok(clock_control_on(clock, NULL));
	zassert_equal(clock_control_off(clock, NULL), -ENOTSUP);
}

/* A previous application can leave any configuration, because a system reset does not change it */
ZTEST(clock, test_init_after_other_configuration)
{
	uint32_t rate;

	sys_write32(OPT_CLK_CTRL_EN, OPT);
	sys_write32(3, SOURCE);
	sys_write32(PLL_CFG_COMMIT, PLL_CFG);
	k_busy_wait(100);
	zassert_ok(clock_control_get_rate(clock, NULL, &rate));
	zassert_equal(rate, 18432000 / 4);

	/* Without clock control, the divider is still active */
	sys_write32(0, OPT);
	zassert_ok(clock_control_get_rate(clock, NULL, &rate));
	zassert_equal(rate, 18432000 / 4);

	zassert_ok(clock->ops.init(clock));
	check_clock();
}

/* With a wrong input frequency of the PLL, COMMIT stays set */
ZTEST(clock, test_init_after_failed_commit)
{
	sys_write32(0, OPT);
	sys_write32(OPT_CLK_CTRL_EN, OPT);
	sys_write32(SOURCE_EXT_NOT_INT, SOURCE);
	sys_write32(PLL_CFG_COMMIT | PLL_CFG_RDIV_2 | PLL_CFG_OUT_SEL, PLL_CFG);
	k_busy_wait(50000);
	zassert_not_equal(sys_read32(PLL_CFG) & PLL_CFG_COMMIT, 0);

	zassert_ok(clock->ops.init(clock));
	check_clock();
}

/* Duration of the setup */
ZTEST(clock, test_setup_time)
{
	uint32_t start = k_cycle_get_32();

	zassert_ok(clock->ops.init(clock));
	/* The clock changes during the setup, so this is only the order of magnitude */
	TC_PRINT("VALUE setup_time %u cycles\n", k_cycle_get_32() - start);
}

ZTEST_SUITE(clock, NULL, NULL, NULL, NULL, NULL);
