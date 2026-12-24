/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/* Tests of the DAC driver without a connection to the output. They only see the register. */

#include <zephyr/device.h>
#include <zephyr/drivers/dac.h>
#include <zephyr/sys/sys_io.h>
#include <zephyr/ztest.h>

#define DAC_NODE DT_NODELABEL(dac)
#define DAC1     DT_REG_ADDR(DAC_NODE)
#define DAC1_EN  BIT(15)

static const struct device *const dac = DEVICE_DT_GET(DAC_NODE);

static const struct dac_channel_cfg channel = {
	.channel_id = 0,
	.resolution = 6,
};

/* The output is off after a reset. Runs first, because the tests are sorted by name. */
ZTEST(dac, test_0_disabled_after_boot)
{
	zassert_true(device_is_ready(dac));
	zassert_equal(sys_read32(DAC1), 0);
}

/* All 64 values reach the register, and refused values do not change it */
ZTEST(dac, test_write_value)
{
	zassert_ok(dac_channel_setup(dac, &channel));
	for (uint32_t value = 0; value < 64; value++) {
		zassert_ok(dac_write_value(dac, 0, value));
		zassert_equal(sys_read32(DAC1), DAC1_EN | value);
	}

	/* The setup and refused values do not change the output */
	zassert_ok(dac_channel_setup(dac, &channel));
	zassert_equal(dac_write_value(dac, 0, 64), -EINVAL);
	zassert_equal(dac_write_value(dac, 1, 0), -EINVAL);
	zassert_equal(sys_read32(DAC1), DAC1_EN | 63);
}

/* Other channels, resolutions, and a buffered or internal output return an error */
ZTEST(dac, test_unsupported_setup)
{
	struct dac_channel_cfg cfg = channel;

	cfg.channel_id = 1;
	zassert_equal(dac_channel_setup(dac, &cfg), -EINVAL);

	cfg = channel;
	cfg.resolution = 8;
	zassert_equal(dac_channel_setup(dac, &cfg), -ENOTSUP);

	cfg = channel;
	cfg.buffered = true;
	zassert_equal(dac_channel_setup(dac, &cfg), -ENOTSUP);

	cfg = channel;
	cfg.internal = true;
	zassert_equal(dac_channel_setup(dac, &cfg), -ENOTSUP);
}

ZTEST_SUITE(dac, NULL, NULL, NULL, NULL, NULL);
