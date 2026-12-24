/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

#include <zephyr/drivers/adc.h>
#include <zephyr/drivers/sensor.h>
#include <zephyr/dt-bindings/adc/max22522-adc.h>
#include <zephyr/ztest.h>

static const struct device *const sensor = DEVICE_DT_GET(DT_NODELABEL(die_temp));
static const struct device *const adc = DEVICE_DT_GET(DT_NODELABEL(adc));

static int64_t read_temperature(void)
{
	struct sensor_value value;

	zassert_ok(sensor_sample_fetch_chan(sensor, SENSOR_CHAN_DIE_TEMP));
	zassert_ok(sensor_channel_get(sensor, SENSOR_CHAN_DIE_TEMP, &value));

	return sensor_value_to_milli(&value);
}

/* The accuracy is typically 13 °C, so this does not check more than a plausible value */
ZTEST(die_temp, test_plausible)
{
	int64_t temperature = read_temperature();

	TC_PRINT("VALUE temperature %lld m°C\n", temperature);
	zassert_between_inclusive(temperature, 10000, 60000);
}

/* 100 readings stay within 1.5 °C */
ZTEST(die_temp, test_repeated)
{
	int64_t first = read_temperature();

	for (int i = 0; i < 100; i++) {
		zassert_within(read_temperature(), first, 1500);
	}
}

/* The sensor still works after another channel was used */
ZTEST(die_temp, test_shared_adc)
{
	const struct adc_channel_cfg channel = {
		.gain = ADC_GAIN_1,
		.reference = ADC_REF_INTERNAL,
		.acquisition_time = ADC_ACQ_TIME_DEFAULT,
		.channel_id = 0,
		.input_positive = MAX22522_ADC_BUF_REF,
	};
	int16_t sample;
	const struct adc_sequence sequence = {
		.channels = BIT(0),
		.buffer = &sample,
		.buffer_size = sizeof(sample),
		.resolution = 12,
	};
	int64_t before = read_temperature();

	zassert_ok(adc_channel_setup(adc, &channel));
	zassert_ok(adc_read(adc, &sequence));
	zassert_within(sample * 1250 / 4096, 719, 19);
	zassert_within(read_temperature(), before, 1500);
}

/* Only the die temperature is supported */
ZTEST(die_temp, test_unsupported_channel)
{
	struct sensor_value value;

	zassert_equal(sensor_sample_fetch_chan(sensor, SENSOR_CHAN_AMBIENT_TEMP), -ENOTSUP);
	zassert_equal(sensor_channel_get(sensor, SENSOR_CHAN_AMBIENT_TEMP, &value), -ENOTSUP);
}

ZTEST_SUITE(die_temp, NULL, NULL, NULL, NULL, NULL);
