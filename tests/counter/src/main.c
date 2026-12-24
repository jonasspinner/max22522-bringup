/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/* Cases that tests/drivers/counter/counter_basic_api of Zephyr does not check */

#include <zephyr/drivers/counter.h>
#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#define TOP 10000U

static const struct device *const counter = DEVICE_DT_GET(DT_NODELABEL(counter));
static volatile uint32_t alarms;
static volatile uint32_t alarm_ticks;
static volatile uint32_t tops;

static void alarm_handler(const struct device *dev, uint8_t chan_id, uint32_t ticks,
			  void *user_data)
{
	alarm_ticks = ticks;
	alarms++;
}

static void top_handler(const struct device *dev, void *user_data)
{
	tops++;
}

static int set_top(uint32_t ticks, uint32_t flags)
{
	const struct counter_top_cfg cfg = {
		.ticks = ticks,
		.callback = top_handler,
		.flags = flags,
	};

	return counter_set_top_value(counter, &cfg);
}

static int set_alarm(uint32_t ticks, uint32_t flags)
{
	const struct counter_alarm_cfg cfg = {
		.callback = alarm_handler,
		.ticks = ticks,
		.flags = flags,
	};

	return counter_set_channel_alarm(counter, 0, &cfg);
}

static uint32_t value(void)
{
	uint32_t ticks;

	zassert_ok(counter_get_value(counter, &ticks));

	return ticks;
}

static void before(void *fixture)
{
	(void)counter_cancel_channel_alarm(counter, 0);
	(void)counter_stop(counter);
	zassert_ok(counter_set_guard_period(counter, 0, COUNTER_GUARD_PERIOD_LATE_TO_SET));
	zassert_ok(set_top(UINT32_MAX, 0));
	alarms = 0;
	tops = 0;
}

/* The counter runs at the reported frequency, which is the system clock */
ZTEST(counter, test_frequency)
{
	uint32_t start;
	uint32_t ticks;

	zassert_equal(counter_get_frequency(counter), sys_clock_hw_cycles_per_sec());
	zassert_ok(counter_start(counter));
	start = value();
	k_busy_wait(100000);
	ticks = value() - start;
	zassert_within(ticks, counter_get_frequency(counter) / 10,
		       counter_get_frequency(counter) / 1000);
}

/* Stopping also resets the counter to 0 */
ZTEST(counter, test_stop_resets)
{
	zassert_equal(value(), 0);
	zassert_ok(counter_start(counter));
	k_busy_wait(1000);
	zassert_true(value() > 0);
	zassert_ok(counter_stop(counter));
	zassert_equal(value(), 0);
	k_busy_wait(1000);
	zassert_equal(value(), 0);
}

/* A reset works while the counter runs and while it is stopped */
ZTEST(counter, test_reset)
{
	zassert_ok(counter_start(counter));
	k_busy_wait(10000);
	zassert_ok(counter_reset(counter));
	zassert_true(value() < counter_us_to_ticks(counter, 1000));
	k_busy_wait(1000);
	zassert_true(value() > 0);
	zassert_ok(counter_stop(counter));
	zassert_ok(counter_reset(counter));
	k_busy_wait(100);
	zassert_equal(value(), 0);
}

/* The first and last value are reached like all others */
ZTEST(counter, test_alarm_at_limits)
{
	static const uint32_t ticks[] = {0, 1, 2, TOP / 2, TOP - 1, TOP};

	zassert_ok(set_top(TOP, 0));
	zassert_ok(counter_start(counter));
	ARRAY_FOR_EACH(ticks, i) {
		/* An alarm that is only just reached can be late */
		int ret = set_alarm(ticks[i], COUNTER_ALARM_CFG_ABSOLUTE |
						      COUNTER_ALARM_CFG_EXPIRE_WHEN_LATE);

		zassert_true(ret == 0 || ret == -ETIME);
		k_busy_wait(2000);
		zassert_equal(alarms, i + 1, "%u ticks: %u alarms", ticks[i], alarms);
	}
}

/* Every alarm expires exactly once, no matter how short it is */
ZTEST(counter, test_short_alarms)
{
	uint32_t expected = 0;

	zassert_ok(set_top(TOP, 0));
	zassert_ok(counter_start(counter));
	for (uint32_t ticks = 0; ticks < 600; ticks++) {
		zassert_ok(set_alarm(ticks, 0));
		k_busy_wait(100);
		expected++;
		zassert_equal(alarms, expected, "%u ticks: %u alarms instead of %u", ticks, alarms,
			      expected);
	}
}

/* Absolute alarms in the past return -ETIME, and expire immediately on request */
ZTEST(counter, test_late_alarm)
{
	uint32_t now;

	zassert_ok(counter_set_guard_period(counter, UINT32_MAX / 2,
					    COUNTER_GUARD_PERIOD_LATE_TO_SET));
	zassert_ok(counter_start(counter));
	k_busy_wait(1000);
	now = value();
	zassert_equal(set_alarm(now - 100, COUNTER_ALARM_CFG_ABSOLUTE), -ETIME);
	k_busy_wait(100);
	zassert_equal(alarms, 0);
	zassert_equal(set_alarm(now - 100,
				COUNTER_ALARM_CFG_ABSOLUTE | COUNTER_ALARM_CFG_EXPIRE_WHEN_LATE),
		      -ETIME);
	k_busy_wait(100);
	zassert_equal(alarms, 1);
	zassert_ok(set_alarm(value() + 10000, COUNTER_ALARM_CFG_ABSOLUTE));
	k_busy_wait(1000);
	zassert_equal(alarms, 2);
}

/* A cancelled alarm does not expire. Only one alarm is possible at a time. */
ZTEST(counter, test_cancel)
{
	zassert_ok(counter_start(counter));
	zassert_ok(set_alarm(counter_us_to_ticks(counter, 1000), 0));
	zassert_equal(set_alarm(1, 0), -EBUSY);
	zassert_equal(set_top(TOP, 0), -EBUSY);
	zassert_ok(counter_cancel_channel_alarm(counter, 0));
	k_busy_wait(2000);
	zassert_equal(alarms, 0);
}

/* Time from the alarm to its handler */
ZTEST(counter, test_alarm_latency)
{
	uint32_t start;

	zassert_ok(counter_start(counter));
	start = value() + 20000;
	zassert_ok(set_alarm(start, COUNTER_ALARM_CFG_ABSOLUTE));
	k_busy_wait(2000);
	zassert_equal(alarms, 1);
	TC_PRINT("VALUE handler_after_alarm %u cycles\n", alarm_ticks - start);
	zassert_true(alarm_ticks - start < 1000);
}

/* The handler of the top value runs once per period */
ZTEST(counter, test_top_callbacks)
{
	uint32_t period = counter_get_frequency(counter) / 1000;

	zassert_ok(set_top(period - 1, 0));
	zassert_ok(counter_start(counter));
	k_busy_wait(100500);
	zassert_ok(counter_stop(counter));
	zassert_within(tops, 100, 1, "%u", tops);
}

/* Changes of the top value while the counter runs */
ZTEST(counter, test_change_top)
{
	zassert_equal(set_top(0, 0), -EINVAL);
	zassert_ok(counter_start(counter));
	k_busy_wait(1000);
	/* The counter continues if it is below the new value */
	zassert_ok(set_top(UINT32_MAX / 2, COUNTER_TOP_CFG_DONT_RESET));
	zassert_true(value() > TOP);
	/* It cannot continue above the new value */
	zassert_equal(set_top(TOP, COUNTER_TOP_CFG_DONT_RESET), -ETIME);
	zassert_true(value() <= TOP);
	zassert_equal(counter_get_top_value(counter), TOP);
	zassert_equal(set_alarm(TOP + 1, 0), -EINVAL);
}

ZTEST_SUITE(counter, NULL, NULL, before, NULL, NULL);
