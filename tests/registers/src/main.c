/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Behavior of the hardware that the drivers rely on. The program has no drivers for these
 * peripherals and accesses their registers directly. Lines with VALUE are for the test report.
 */

#include <zephyr/kernel.h>
#include <zephyr/sys/sys_io.h>
#include <zephyr/ztest.h>

#define ADC_BASE    DT_REG_ADDR(DT_NODELABEL(adc))
#define ADC_CONV    (ADC_BASE + 0x00)
#define ADC_CTRL    (ADC_BASE + 0x08)
#define ADC_INT     (ADC_BASE + 0x14)
#define ADC_AVERAGE (ADC_BASE + 0x20)

#define ADC_CONV_MODE_SOFTWARE BIT(9)
/* Internal reference without buffer against AGND */
#define ADC_CONV_START         BIT(15)
#define ADC_CONV_START_REF     (ADC_CONV_START | ADC_CONV_MODE_SOFTWARE | (3 << 6) | (2 << 4))
#define ADC_CTRL_READY         BIT(15)
#define ADC_CTRL_INIT          (3 << 12)
#define ADC_INT_CONV           BIT(2)

#define TIMER_BASE    DT_REG_ADDR(DT_NODELABEL(enhanced_timer))
#define TIMER_COUNTER (TIMER_BASE + 0x00)
#define TIMER_LIMIT   (TIMER_BASE + 0x04)
#define TIMER_COMPARE (TIMER_BASE + 0x08)
#define TIMER_CONFIG  (TIMER_BASE + 0x0c)
#define TIMER_STATUS  (TIMER_BASE + 0x14)

#define TIMER_CONFIG_ENABLE_CYCLE BIT(0)
#define TIMER_STATUS_EXT_THRES    BIT(3)
#define TIMER_STATUS_STOP         BIT(2)
#define TIMER_STATUS_COMPARE      BIT(1)
#define TIMER_STATUS_OVERFLOW     BIT(0)

#define VALUE(name, unit, format, ...) TC_PRINT("VALUE " name " " format " " unit "\n", __VA_ARGS__)

/* The ADC is ready some time after its initialization */
ZTEST(registers, test_0_adc_startup)
{
	uint32_t start = k_cycle_get_32();

	zassert_equal(sys_read32(ADC_CTRL) & ADC_CTRL_READY, 0, "ready before the initialization");
	sys_write32(ADC_CTRL_INIT, ADC_CTRL);
	zassert_true(WAIT_FOR((sys_read32(ADC_CTRL) & ADC_CTRL_READY) != 0, 20000, k_busy_wait(1)));
	VALUE("startup", "us", "%u", k_cyc_to_us_near32(k_cycle_get_32() - start));
}

static uint32_t convert(uint32_t delay, uint32_t log_samples)
{
	unsigned int key = irq_lock();
	uint32_t cycles;

	sys_write32(0, ADC_CONV);
	sys_write32(delay << 3 | log_samples, ADC_AVERAGE);
	sys_write32(ADC_INT_CONV, ADC_INT);
	cycles = k_cycle_get_32();
	sys_write32(ADC_CONV_START_REF, ADC_CONV);
	while ((sys_read32(ADC_INT) & ADC_INT_CONV) == 0) {
	}
	cycles = k_cycle_get_32() - cycles;
	irq_unlock(key);

	return cycles;
}

/* A sample takes 26 cycles more than ADC_AVG_DLY, and at least 33 cycles */
ZTEST(registers, test_adc_sample_time)
{
	static const uint16_t delays[] = {0, 1, 6, 7, 8, 100, 1000, 10000};
	uint32_t cycles[ARRAY_SIZE(delays)];

	ARRAY_FOR_EACH(delays, i) {
		/* The difference does not contain the time to start and to poll */
		cycles[i] = (convert(delays[i], 5) - convert(delays[i], 0) + 15) / 31;
		TC_PRINT("VALUE sample_time_with_delay_%u %u cycles\n", delays[i], cycles[i]);
	}
	ARRAY_FOR_EACH(delays, i) {
		zassert_within(cycles[i], MAX(delays[i], 7) + 26, 1);
	}
}

/* ADC_AVG_DLY also delays a conversion of a single sample */
ZTEST(registers, test_adc_delay_single_sample)
{
	uint32_t difference = convert(10000, 0) - convert(0, 0);

	VALUE("delay_single_sample", "cycles", "%u", difference);
	zassert_within(difference, 10000, 50);
}

/* A new value of ADC_AVG_DLY has an effect without switching the conversion mode off */
ZTEST(registers, test_adc_delay_while_on)
{
	unsigned int key = irq_lock();
	uint32_t cycles[2];

	sys_write32(0, ADC_CONV);
	sys_write32(0, ADC_AVERAGE);
	sys_write32(ADC_CONV_START_REF & ~ADC_CONV_START, ADC_CONV);
	for (int i = 0; i < 2; i++) {
		sys_write32(10000 * i << 3, ADC_AVERAGE);
		sys_write32(ADC_INT_CONV, ADC_INT);
		cycles[i] = k_cycle_get_32();
		sys_write32(ADC_CONV_START_REF, ADC_CONV);
		while ((sys_read32(ADC_INT) & ADC_INT_CONV) == 0) {
		}
		cycles[i] = k_cycle_get_32() - cycles[i];
	}
	sys_write32(0, ADC_CONV);
	irq_unlock(key);
	VALUE("difference", "cycles", "%u", cycles[1] - cycles[0]);
	zassert_within(cycles[1] - cycles[0], 10000, 50);
}

static void timer_start(uint32_t limit, uint32_t compare)
{
	sys_write32(0, TIMER_CONFIG);
	sys_write32(limit, TIMER_LIMIT);
	sys_write32(compare, TIMER_COMPARE);
	sys_write32(TIMER_STATUS_COMPARE | TIMER_STATUS_OVERFLOW | TIMER_STATUS_STOP, TIMER_STATUS);
	sys_write32(TIMER_CONFIG_ENABLE_CYCLE, TIMER_CONFIG);
}

/* ENABLE_CYCLE counts without PWM or TOGGLE, at the rate of HCLK */
ZTEST(registers, test_timer_counts_hclk)
{
	uint32_t cycles;
	uint32_t ticks;
	unsigned int key;

	timer_start(UINT32_MAX, 0);
	key = irq_lock();
	cycles = k_cycle_get_32();
	ticks = sys_read32(TIMER_COUNTER);
	k_busy_wait(100);
	cycles = k_cycle_get_32() - cycles;
	ticks = sys_read32(TIMER_COUNTER) - ticks;
	irq_unlock(key);
	sys_write32(0, TIMER_CONFIG);
	VALUE("systick", "cycles", "%u", cycles);
	VALUE("timer", "ticks", "%u", ticks);
	zassert_within(ticks, cycles, cycles / 50);
}

/* Clearing ENABLE_CYCLE stops the counter, resets it to 0 and sets STOP_FLAG */
ZTEST(registers, test_timer_stop_resets)
{
	timer_start(UINT32_MAX, 0);
	k_busy_wait(10);
	zassert_not_equal(sys_read32(TIMER_COUNTER), 0);
	zassert_equal(sys_read32(TIMER_STATUS) & TIMER_STATUS_STOP, 0);
	sys_write32(0, TIMER_CONFIG);
	k_busy_wait(1);
	zassert_equal(sys_read32(TIMER_COUNTER), 0);
	zassert_not_equal(sys_read32(TIMER_STATUS) & TIMER_STATUS_STOP, 0);
}

/* A counter above a new limit starts again from 0 */
ZTEST(registers, test_timer_limit_below_counter)
{
	uint32_t highest = 0;

	timer_start(UINT32_MAX, UINT32_MAX);
	k_busy_wait(1000);
	zassert_true(sys_read32(TIMER_COUNTER) > 10000);
	sys_write32(1000, TIMER_LIMIT);
	for (int i = 0; i < 1000; i++) {
		highest = MAX(highest, sys_read32(TIMER_COUNTER));
	}
	sys_write32(0, TIMER_CONFIG);
	VALUE("highest_after_new_limit", "", "%u", highest);
	zassert_true(highest <= 1000);
}

/* The flags are also set while their interrupts are disabled */
ZTEST(registers, test_timer_flags)
{
	timer_start(1000, 500);
	k_busy_wait(100);
	zassert_equal(sys_read32(TIMER_STATUS) & (TIMER_STATUS_COMPARE | TIMER_STATUS_OVERFLOW),
		      TIMER_STATUS_COMPARE | TIMER_STATUS_OVERFLOW);
	sys_write32(0, TIMER_CONFIG);
	sys_write32(TIMER_STATUS_COMPARE | TIMER_STATUS_OVERFLOW, TIMER_STATUS);
	zassert_equal(sys_read32(TIMER_STATUS) & (TIMER_STATUS_COMPARE | TIMER_STATUS_OVERFLOW), 0);
}

ZTEST_SUITE(registers, NULL, NULL, NULL, NULL, NULL);
