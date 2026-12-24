/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Tests of the GPIO and pinctrl drivers that need no wires. Nothing may be connected to J4. The
 * pull resistors of a pin generate its input signal.
 */

#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/pinctrl.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/sys_io.h>
#include <zephyr/ztest.h>

#define GPIO1_BASE     DT_REG_ADDR(DT_NODELABEL(gpio1))
#define GPIO1_PUD_DIS  (GPIO1_BASE + 0x08)
#define GPIO1_PUD_SEL  (GPIO1_BASE + 0x0c)
#define GPIO1_ALT_FUNC (GPIO1_BASE + 0x10)
#define GPIO1_EN       (GPIO1_BASE + 0x14)

#define IRQ_PIN 0

#define PINCTRL_STATE_GPIO PINCTRL_STATE_PRIV_START

PINCTRL_DT_DEFINE(DT_NODELABEL(pinctrl_user));

static const struct device *const gpio1 = DEVICE_DT_GET(DT_NODELABEL(gpio1));
static const struct device *const gpio2 = DEVICE_DT_GET(DT_NODELABEL(gpio2));

/* GPIO1_1 and GPIO1_2 have pull-ups on the board */
static const gpio_pin_t free_pins[] = {0, 3, 4, 5, 6};

static struct gpio_callback callback;
static volatile int calls;
static volatile int stop_after;

static void set_pull(gpio_flags_t pull)
{
	zassert_ok(gpio_pin_configure(gpio1, IRQ_PIN, GPIO_INPUT | pull));
	k_busy_wait(100);
}

static void handler(const struct device *dev, struct gpio_callback *cb, uint32_t pins)
{
	zassert_equal(pins, BIT(IRQ_PIN));
	calls++;
	if (calls == stop_after) {
		gpio_pin_interrupt_configure(dev, IRQ_PIN, GPIO_INT_DISABLE);
	}
}

static int count_calls(gpio_flags_t pull)
{
	calls = 0;
	set_pull(pull);

	return calls;
}

/* The pull-up and pull-down resistors */
ZTEST(gpio, test_pull)
{
	ARRAY_FOR_EACH(free_pins, i) {
		zassert_ok(gpio_pin_configure(gpio1, free_pins[i], GPIO_INPUT | GPIO_PULL_UP));
		k_busy_wait(100);
		zassert_equal(gpio_pin_get_raw(gpio1, free_pins[i]), 1, "pin %u", free_pins[i]);
		zassert_ok(gpio_pin_configure(gpio1, free_pins[i], GPIO_INPUT | GPIO_PULL_DOWN));
		k_busy_wait(100);
		zassert_equal(gpio_pin_get_raw(gpio1, free_pins[i]), 0, "pin %u", free_pins[i]);
	}
}

/* Push-pull outputs win against the pull resistors */
ZTEST(gpio, test_push_pull)
{
	ARRAY_FOR_EACH(free_pins, i) {
		gpio_pin_t pin = free_pins[i];

		/* The pull works against the output */
		zassert_ok(gpio_pin_configure(gpio1, pin, GPIO_OUTPUT_HIGH | GPIO_PULL_DOWN));
		k_busy_wait(100);
		zassert_equal(gpio_pin_get_raw(gpio1, pin), 1, "pin %u", pin);
		zassert_ok(gpio_pin_toggle(gpio1, pin));
		k_busy_wait(100);
		zassert_equal(gpio_pin_get_raw(gpio1, pin), 0, "pin %u", pin);
		zassert_ok(gpio_pin_set_raw(gpio1, pin, 1));
		k_busy_wait(100);
		zassert_equal(gpio_pin_get_raw(gpio1, pin), 1, "pin %u", pin);
	}
}

/* An open-drain output only drives the low level */
ZTEST(gpio, test_open_drain)
{
	zassert_ok(gpio_pin_configure(gpio1, 3,
				      GPIO_OUTPUT_HIGH | GPIO_OPEN_DRAIN | GPIO_PULL_DOWN));
	k_busy_wait(100);
	zassert_equal(gpio_pin_get_raw(gpio1, 3), 0, "high level is driven");
	zassert_ok(gpio_pin_configure(gpio1, 3, GPIO_OUTPUT_HIGH | GPIO_OPEN_DRAIN | GPIO_PULL_UP));
	k_busy_wait(100);
	zassert_equal(gpio_pin_get_raw(gpio1, 3), 1);
	zassert_ok(gpio_pin_set_raw(gpio1, 3, 0));
	k_busy_wait(100);
	zassert_equal(gpio_pin_get_raw(gpio1, 3), 0);
}

/* An open-source output only drives the high level */
ZTEST(gpio, test_open_source)
{
	zassert_ok(gpio_pin_configure(gpio1, 3, GPIO_OUTPUT_LOW | GPIO_OPEN_SOURCE | GPIO_PULL_UP));
	k_busy_wait(100);
	zassert_equal(gpio_pin_get_raw(gpio1, 3), 1, "low level is driven");
	zassert_ok(gpio_pin_configure(gpio1, 3,
				      GPIO_OUTPUT_LOW | GPIO_OPEN_SOURCE | GPIO_PULL_DOWN));
	zassert_ok(gpio_pin_set_raw(gpio1, 3, 1));
	k_busy_wait(100);
	zassert_equal(gpio_pin_get_raw(gpio1, 3), 1);
}

/* Every selected edge at GPIO1_0 causes one interrupt, for both levels at the start */
ZTEST(gpio, test_edge_interrupts)
{
	static const struct {
		gpio_flags_t flags;
		int rising;
		int falling;
	} cases[] = {
		{GPIO_INT_EDGE_RISING, 1, 0},
		{GPIO_INT_EDGE_FALLING, 0, 1},
		{GPIO_INT_EDGE_BOTH, 1, 1},
	};

	ARRAY_FOR_EACH(cases, i) {
		for (int start = 0; start < 2; start++) {
			set_pull(start ? GPIO_PULL_UP : GPIO_PULL_DOWN);
			calls = 0;
			zassert_ok(gpio_pin_interrupt_configure(gpio1, IRQ_PIN, cases[i].flags));
			k_busy_wait(100);
			zassert_equal(calls, 0, "case %u: call without an edge", i);
			if (start) {
				zassert_equal(count_calls(GPIO_PULL_DOWN), cases[i].falling);
			}
			for (int n = 0; n < 20; n++) {
				zassert_equal(count_calls(GPIO_PULL_UP), cases[i].rising);
				zassert_equal(count_calls(GPIO_PULL_DOWN), cases[i].falling);
			}
			zassert_ok(gpio_pin_interrupt_configure(gpio1, IRQ_PIN, GPIO_INT_DISABLE));
			zassert_equal(count_calls(GPIO_PULL_UP), 0);
			zassert_equal(count_calls(GPIO_PULL_DOWN), 0);
		}
	}
}

/* Level interrupts repeat until the handler disables them */
ZTEST(gpio, test_level_interrupts)
{
	for (int high = 0; high < 2; high++) {
		set_pull(high ? GPIO_PULL_DOWN : GPIO_PULL_UP);
		stop_after = 3;
		calls = 0;
		zassert_ok(gpio_pin_interrupt_configure(gpio1, IRQ_PIN, high ? GPIO_INT_LEVEL_HIGH
									    : GPIO_INT_LEVEL_LOW));
		k_busy_wait(100);
		zassert_equal(calls, 0, "call at the wrong level");
		/* The interrupt repeats until the handler disables it */
		zassert_equal(count_calls(high ? GPIO_PULL_UP : GPIO_PULL_DOWN), 3);
	}
}

/* Other pins and outputs have no interrupts */
ZTEST(gpio, test_interrupt_limits)
{
	zassert_equal(gpio_pin_interrupt_configure(gpio1, 3, GPIO_INT_EDGE_RISING), -ENOTSUP);
	zassert_ok(gpio_pin_interrupt_configure(gpio1, 3, GPIO_INT_DISABLE));

	zassert_ok(gpio_pin_configure(gpio1, IRQ_PIN, GPIO_OUTPUT_LOW));
	zassert_equal(gpio_pin_interrupt_configure(gpio1, IRQ_PIN, GPIO_INT_EDGE_RISING), -ENOTSUP);

	set_pull(GPIO_PULL_DOWN);
	zassert_ok(gpio_pin_interrupt_configure(gpio1, IRQ_PIN, GPIO_INT_EDGE_RISING));
	zassert_equal(gpio_pin_configure(gpio1, IRQ_PIN, GPIO_OUTPUT_LOW), -EBUSY);
}

/* Outputs of one bank do not change the other one */
ZTEST(gpio, test_banks_are_independent)
{
	zassert_ok(gpio_pin_configure(gpio1, 3, GPIO_OUTPUT_HIGH));
	zassert_ok(gpio_pin_configure(gpio2, 0, GPIO_OUTPUT_LOW));
	k_busy_wait(100);
	zassert_equal(gpio_pin_get_raw(gpio1, 3), 1);
	zassert_equal(gpio_pin_get_raw(gpio2, 0), 0);
	zassert_ok(gpio_pin_set_raw(gpio2, 0, 1));
	k_busy_wait(100);
	zassert_equal(gpio_pin_get_raw(gpio1, 3), 1);
	zassert_equal(gpio_pin_get_raw(gpio2, 0), 1);
}

/* The pinctrl driver sets alternate function and pull resistors */
ZTEST(gpio, test_pinctrl)
{
	const struct pinctrl_dev_config *config =
		PINCTRL_DT_DEV_CONFIG_GET(DT_NODELABEL(pinctrl_user));

	zassert_ok(pinctrl_apply_state(config, PINCTRL_STATE_DEFAULT));
	zassert_equal(sys_read32(GPIO1_ALT_FUNC), BIT(5));
	zassert_equal(sys_read32(GPIO1_PUD_DIS) & BIT(3), BIT(3));

	zassert_ok(pinctrl_apply_state(config, PINCTRL_STATE_GPIO));
	zassert_equal(sys_read32(GPIO1_ALT_FUNC), 0);
	zassert_equal(sys_read32(GPIO1_PUD_DIS) & BIT(3), 0);
	zassert_equal(sys_read32(GPIO1_PUD_SEL) & BIT(3), BIT(3));
	k_busy_wait(100);
	zassert_equal(gpio_pin_get_raw(gpio1, 3), 1);
}

static void *setup(void)
{
	zassert_true(device_is_ready(gpio1));
	zassert_true(device_is_ready(gpio2));
	gpio_init_callback(&callback, handler, BIT(IRQ_PIN));
	zassert_ok(gpio_add_callback(gpio1, &callback));

	return NULL;
}

static void reset_pins(void *fixture)
{
	ARG_UNUSED(fixture);

	stop_after = 0;
	gpio_pin_interrupt_configure(gpio1, IRQ_PIN, GPIO_INT_DISABLE);
	ARRAY_FOR_EACH(free_pins, i) {
		gpio_pin_configure(gpio1, free_pins[i], GPIO_INPUT);
	}
	gpio_pin_configure(gpio2, 0, GPIO_INPUT);
}

ZTEST_SUITE(gpio, NULL, setup, reset_pins, reset_pins, NULL);
