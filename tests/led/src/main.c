/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/* Checks the registers. Whether the LEDs light up has to be checked by eye. */

#include <zephyr/drivers/led.h>
#include <zephyr/sys/sys_io.h>
#include <zephyr/ztest.h>

#define LEDS_NODE DT_NODELABEL(led_outputs)

static const struct device *const leds = DEVICE_DT_GET(LEDS_NODE);

static uint16_t pattern(uint32_t led)
{
	mm_reg_t base = DT_REG_ADDR(LEDS_NODE) + 8 * led;

	return sys_read32(base) << 8 | sys_read32(base + 4);
}

static void before(void *fixture)
{
	zassert_ok(led_off(leds, 0));
	zassert_ok(led_off(leds, 1));
}

/* Both LEDs switch independently */
ZTEST(led, test_on_off)
{
	for (uint32_t led = 0; led < 2; led++) {
		zassert_ok(led_on(leds, led));
		zassert_equal(pattern(led), 0xffff);
		zassert_equal(pattern(1 - led), 0);
		zassert_ok(led_off(leds, led));
		zassert_equal(pattern(led), 0);
	}
}

/* Any brightness above 0 turns the LED on */
ZTEST(led, test_brightness)
{
	zassert_ok(led_set_brightness(leds, 0, 1));
	zassert_equal(pattern(0), 0xffff);
	zassert_ok(led_set_brightness(leds, 0, 0));
	zassert_equal(pattern(0), 0);
}

/* Times are rounded to steps of 63 ms */
ZTEST(led, test_blink)
{
	static const struct {
		uint32_t on;
		uint32_t off;
		uint16_t pattern;
	} cases[] = {
		{500, 500, 0xff00}, {250, 250, 0xf0f0}, {126, 126, 0xcccc}, {63, 63, 0xaaaa},
		{1, 1, 0xaaaa},     {63, 945, 0x8000},  {945, 63, 0xfffe},  {63, 189, 0x8888},
	};

	ARRAY_FOR_EACH_PTR(cases, c) {
		zassert_ok(led_blink(leds, 1, c->on, c->off));
		zassert_equal(pattern(1), c->pattern, "%u ms, %u ms: 0x%04x", c->on, c->off,
			      pattern(1));
		zassert_equal(pattern(0), 0);
	}
}

/* Unknown LEDs and times that do not fit into the pattern return an error */
ZTEST(led, test_errors)
{
	zassert_equal(led_on(leds, 2), -EINVAL);
	zassert_equal(led_off(leds, 2), -EINVAL);
	zassert_equal(led_blink(leds, 2, 500, 500), -EINVAL);
	zassert_equal(led_blink(leds, 0, 0, 500), -EINVAL);
	zassert_equal(led_blink(leds, 0, 500, 0), -EINVAL);
	/* 3 and 32 steps do not fit into the pattern of 16 steps */
	zassert_equal(led_blink(leds, 0, 126, 63), -ENOTSUP);
	zassert_equal(led_blink(leds, 0, 1000, 1000), -ENOTSUP);
	zassert_equal(led_blink(leds, 0, UINT32_MAX, UINT32_MAX), -ENOTSUP);
	zassert_equal(pattern(0), 0);
}

ZTEST_SUITE(led, NULL, NULL, before, NULL, NULL);
