/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/* Tests of the ADC driver that only use the internal sources and need no connections. */

#include <zephyr/device.h>
#include <zephyr/drivers/adc.h>
#include <zephyr/dt-bindings/adc/max22522-adc.h>
#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#define CYCLES_PER_SEC DT_PROP(DT_NODELABEL(cpu0), clock_frequency)
#define UNUSED         INT16_MIN

static const struct device *const adc = DEVICE_DT_GET(DT_NODELABEL(adc));

static int16_t samples[64];

static int setup(uint8_t id, uint8_t input, uint16_t acquisition_time)
{
	const struct adc_channel_cfg cfg = {
		.gain = ADC_GAIN_1,
		.reference = ADC_REF_INTERNAL,
		.acquisition_time = acquisition_time,
		.channel_id = id,
		.input_positive = input,
	};

	return adc_channel_setup(adc, &cfg);
}

static int setup_differential(uint8_t id, uint8_t positive, uint8_t negative)
{
	const struct adc_channel_cfg cfg = {
		.gain = ADC_GAIN_1,
		.reference = ADC_REF_INTERNAL,
		.acquisition_time = ADC_ACQ_TIME_DEFAULT,
		.channel_id = id,
		.differential = 1,
		.input_positive = positive,
		.input_negative = negative,
	};

	return adc_channel_setup(adc, &cfg);
}

static struct adc_sequence sequence(uint32_t channels)
{
	return (struct adc_sequence){
		.channels = channels,
		.buffer = samples,
		.buffer_size = sizeof(samples),
		.resolution = 12,
	};
}

static int32_t millivolts(int16_t sample)
{
	return sample * 1250 / 4096;
}

/* Average of 32 samples in mV */
static int32_t measure(uint8_t input, uint16_t acquisition_time)
{
	struct adc_sequence seq = sequence(BIT(0));

	seq.oversampling = 5;
	zassert_ok(setup(0, input, acquisition_time));
	zassert_ok(adc_read(adc, &seq));

	return millivolts(samples[0]);
}

static void before(void *fixture)
{
	ARRAY_FOR_EACH(samples, i) {
		samples[i] = UNUSED;
	}
	zassert_ok(setup(0, MAX22522_ADC_BUF_REF, ADC_ACQ_TIME_DEFAULT));
	zassert_ok(setup(1, MAX22522_ADC_BUF_AGND, ADC_ACQ_TIME_DEFAULT));
	zassert_ok(setup(2, MAX22522_ADC_BUF_TEMP, ADC_ACQ_TIME_DEFAULT));
	zassert_ok(setup(7, MAX22522_ADC_REF, ADC_ACQ_TIME_DEFAULT));
}

/*
 * Readings of the internal sources. The limits include the errors of the buffer (4 mV), offset
 * (2.5 mV) and gain (0.8 %).
 */
ZTEST(adc, test_internal_sources)
{
	int32_t ref = measure(MAX22522_ADC_BUF_REF, ADC_ACQ_TIME_DEFAULT);
	int32_t direct = measure(MAX22522_ADC_REF, ADC_ACQ_TIME_DEFAULT);
	int32_t agnd = measure(MAX22522_ADC_BUF_AGND, ADC_ACQ_TIME_DEFAULT);
	int32_t temp = measure(MAX22522_ADC_BUF_TEMP, ADC_ACQ_TIME_DEFAULT);

	TC_PRINT("VALUE reference_buffered %d mV\n", ref);
	TC_PRINT("VALUE reference_unbuffered %d mV\n", direct);
	TC_PRINT("VALUE agnd %d mV\n", agnd);
	TC_PRINT("VALUE temperature_sensor %d mV\n", temp);
	zassert_equal(adc_ref_internal(adc), 1250);
	zassert_between_inclusive(ref, 700, 738);
	zassert_between_inclusive(direct, 700, 738);
	zassert_between_inclusive(agnd, 0, 12);
	/* 565 to 620 mV at 25 °C, 2 mV/°C, up to 60 °C */
	zassert_between_inclusive(temp, 545, 700);
}

/* Differential readings against AGND and GND */
ZTEST(adc, test_differential)
{
	struct adc_sequence seq = sequence(BIT(3) | BIT(4));

	seq.resolution = 13;
	seq.oversampling = 5;
	zassert_ok(setup_differential(3, MAX22522_ADC_BUF_REF, MAX22522_ADC_AGND));
	zassert_ok(setup_differential(4, MAX22522_ADC_BUF_REF, MAX22522_ADC_GND));
	zassert_ok(adc_read(adc, &seq));
	zassert_within(millivolts(samples[0]), 719, 19);
	zassert_within(samples[0], samples[1], 20);
}

/*
 * Several channels in one sequence. Each source has to settle after the change from the source
 * before.
 */
ZTEST(adc, test_sequence_order)
{
	struct adc_sequence seq = sequence(BIT(0) | BIT(1) | BIT(2) | BIT(7));
	const struct adc_sequence_options options = {.extra_samplings = 9};

	seq.options = &options;
	zassert_ok(adc_read(adc, &seq));
	for (int i = 0; i < 40; i += 4) {
		zassert_within(millivolts(samples[i]), 719, 19);
		zassert_within(millivolts(samples[i + 1]), 5, 7);
		zassert_within(millivolts(samples[i + 2]), 620, 80);
		zassert_within(samples[i + 3], samples[i], 15);
	}
	zassert_equal(samples[40], UNUSED);
}

static uint32_t read_cycles(uint8_t oversampling)
{
	struct adc_sequence seq = sequence(BIT(0));
	uint32_t cycles = k_cycle_get_32();

	seq.oversampling = oversampling;
	zassert_ok(adc_read(adc, &seq));

	return k_cycle_get_32() - cycles;
}

/* The acquisition time extends every sample, and too long times return an error */
ZTEST(adc, test_acquisition_time)
{
	static const struct {
		uint16_t time;
		int32_t cycles;
	} tests[] = {
		{ADC_ACQ_TIME(ADC_ACQ_TIME_TICKS, 5000), 5000},
		{ADC_ACQ_TIME(ADC_ACQ_TIME_TICKS, 16383), 16383},
		{ADC_ACQ_TIME(ADC_ACQ_TIME_MICROSECONDS, 100), CYCLES_PER_SEC / 10000},
		{ADC_ACQ_TIME(ADC_ACQ_TIME_MICROSECONDS, 1000), CYCLES_PER_SEC / 1000},
	};

	ARRAY_FOR_EACH_PTR(tests, test) {
		int32_t cycles;

		zassert_ok(setup(0, MAX22522_ADC_BUF_REF, test->time));

		/* The difference does not contain the time to start and end the sequence */
		cycles = (int32_t)(read_cycles(5) - read_cycles(0)) / 31;
		TC_PRINT("Acquisition time %d, %d cycles per sample\n", test->cycles, cycles);
		zassert_between_inclusive(cycles - test->cycles, 0, 50);
	}

	zassert_equal(setup(0, MAX22522_ADC_BUF_REF, ADC_ACQ_TIME(ADC_ACQ_TIME_MICROSECONDS, 8000)),
		      -EINVAL);
	zassert_equal(setup(0, MAX22522_ADC_BUF_REF, ADC_ACQ_TIME_MAX), -EINVAL);
}

/* Averages of 1 to 32 samples */
ZTEST(adc, test_oversampling)
{
	struct adc_sequence seq = sequence(BIT(0));

	for (seq.oversampling = 0; seq.oversampling <= 5; seq.oversampling++) {
		uint32_t cycles = k_cycle_get_32();

		zassert_ok(adc_read(adc, &seq));
		cycles = k_cycle_get_32() - cycles;
		TC_PRINT("%u samples: %d in %u cycles\n", 1U << seq.oversampling, samples[0],
			 cycles);
		zassert_within(millivolts(samples[0]), 719, 19);
		zassert_true(cycles > (CYCLES_PER_SEC / 100000) << seq.oversampling);
	}
	zassert_equal(adc_read(adc, &seq), -EINVAL);
}

/* Repeated sampling with a fixed interval */
ZTEST(adc, test_interval)
{
	const struct adc_sequence_options options = {.interval_us = 5000, .extra_samplings = 9};
	struct adc_sequence seq = sequence(BIT(0) | BIT(1));
	int64_t start = k_uptime_get();

	seq.options = &options;
	zassert_ok(adc_read(adc, &seq));
	zassert_between_inclusive(k_uptime_get() - start, 45, 52);
	zassert_not_equal(samples[19], UNUSED);
	zassert_equal(samples[20], UNUSED);
}

static int calls;

static enum adc_action repeat_then_finish(const struct device *dev, const struct adc_sequence *seq,
					  uint16_t index)
{
	calls++;
	if (calls <= 3) {
		return ADC_ACTION_REPEAT;
	}

	return index == 2 ? ADC_ACTION_FINISH : ADC_ACTION_CONTINUE;
}

/* The callback can repeat a sampling and finish early */
ZTEST(adc, test_callback)
{
	const struct adc_sequence_options options = {
		.callback = repeat_then_finish,
		.extra_samplings = 9,
	};
	struct adc_sequence seq = sequence(BIT(0) | BIT(1));

	calls = 0;
	seq.options = &options;
	zassert_ok(adc_read(adc, &seq));
	zassert_equal(calls, 6);
	zassert_not_equal(samples[5], UNUSED);
	zassert_equal(samples[6], UNUSED);
}

/* Asynchronous reading, also after an error */
ZTEST(adc, test_async)
{
	struct k_poll_signal signal = K_POLL_SIGNAL_INITIALIZER(signal);
	struct k_poll_event event =
		K_POLL_EVENT_INITIALIZER(K_POLL_TYPE_SIGNAL, K_POLL_MODE_NOTIFY_ONLY, &signal);
	struct adc_sequence seq = sequence(BIT(0));

	zassert_ok(adc_read_async(adc, &seq, &signal));
	zassert_ok(k_poll(&event, 1, K_MSEC(100)));
	zassert_ok(event.signal->result);
	zassert_within(millivolts(samples[0]), 719, 19);

	/* An error must not block the next read */
	seq.channels = 0;
	zassert_equal(adc_read_async(adc, &seq, &signal), -EINVAL);
	seq.channels = BIT(0);
	zassert_ok(adc_read(adc, &seq));
}

/* Unsupported gains, references, channels, inputs and times return an error */
ZTEST(adc, test_unsupported_setup)
{
	struct adc_channel_cfg cfg = {
		.gain = ADC_GAIN_1,
		.reference = ADC_REF_INTERNAL,
		.acquisition_time = ADC_ACQ_TIME_DEFAULT,
	};

	cfg.gain = ADC_GAIN_1_2;
	zassert_equal(adc_channel_setup(adc, &cfg), -EINVAL);
	cfg.gain = ADC_GAIN_1;
	cfg.reference = ADC_REF_VDD_1;
	zassert_equal(adc_channel_setup(adc, &cfg), -EINVAL);
	cfg.reference = ADC_REF_INTERNAL;
	cfg.channel_id = 8;
	zassert_equal(adc_channel_setup(adc, &cfg), -EINVAL);

	/* Reserved inputs */
	zassert_equal(setup(0, 0x02, ADC_ACQ_TIME_DEFAULT), -EINVAL);
	zassert_equal(setup(0, 0x08, ADC_ACQ_TIME_DEFAULT), -EINVAL);
	zassert_equal(setup(0, 0x12, ADC_ACQ_TIME_DEFAULT), -EINVAL);
	zassert_equal(setup(0, 0x20, ADC_ACQ_TIME_DEFAULT), -EINVAL);
	zassert_equal(setup_differential(0, MAX22522_ADC_ADP, 1), -EINVAL);
	zassert_equal(setup_differential(0, MAX22522_ADC_ADP, 4), -EINVAL);
}

/* Unsupported channels, resolutions and buffer sizes return an error */
ZTEST(adc, test_unsupported_read)
{
	const struct adc_sequence_options options = {.extra_samplings = 1};
	struct adc_sequence seq = sequence(BIT(0) | BIT(6));

	/* Channel 6 is not configured */
	zassert_equal(adc_read(adc, &seq), -EINVAL);
	seq.channels = BIT(8);
	zassert_equal(adc_read(adc, &seq), -EINVAL);

	/* Differential and single-ended channels have a different resolution */
	zassert_ok(setup_differential(3, MAX22522_ADC_ADP, MAX22522_ADC_ADN));
	seq.channels = BIT(0) | BIT(3);
	zassert_equal(adc_read(adc, &seq), -EINVAL);
	seq.resolution = 13;
	zassert_equal(adc_read(adc, &seq), -EINVAL);
	seq.channels = BIT(3);
	zassert_ok(adc_read(adc, &seq));

	seq = sequence(BIT(0) | BIT(1));
	seq.options = &options;
	seq.buffer_size = 4 * sizeof(int16_t) - 1;
	samples[0] = UNUSED;
	zassert_equal(adc_read(adc, &seq), -ENOMEM);
	zassert_equal(samples[0], UNUSED);
	seq.buffer_size++;
	zassert_ok(adc_read(adc, &seq));
}

static void *suite_setup(void)
{
	zassert_true(device_is_ready(adc));

	return NULL;
}

ZTEST_SUITE(adc, NULL, suite_setup, before, NULL, NULL);
