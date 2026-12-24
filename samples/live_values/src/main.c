/*
 * Copyright The Zephyr Project Contributors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Shows live values of several drivers on an I2C display:
 *
 * - top: temperature of the die, and the output of the comparator
 * - middle: the last readings of the ADC, with a line above them while the comparator is high
 * - bottom: the current reading of the ADC
 *
 * The DAC generates a triangle. With the wires of the hardware tests, DAC_OUT is connected to ADP,
 * which the ADC measures, and to CIN, the threshold of the comparator. CIP needs a voltage from
 * outside, for example 600 mV from the Nucleo. LED1 (green) is on while CIP is above CIN, and LED2
 * (red) otherwise.
 */

#include <stdio.h>

#include <zephyr/device.h>
#include <zephyr/display/cfb.h>
#include <zephyr/drivers/adc.h>
#include <zephyr/drivers/comparator.h>
#include <zephyr/drivers/dac.h>
#include <zephyr/drivers/display.h>
#include <zephyr/drivers/led.h>
#include <zephyr/drivers/sensor.h>
#include <zephyr/dt-bindings/adc/max22522-adc.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/atomic.h>
#include <zephyr/sys/printk.h>
#include <zephyr/sys/util.h>

/* A new reading and image. The DAC changes with every second one. */
#define INTERVAL_MS 100

/* About 1.24 V without load. ADP tolerates 1.8 V, but the DAC can output up to 5 V. */
#define DAC_MAX 17U

#define ADC_RESOLUTION 12
#define ADC_REF_MV     1250
#define ADC_MAX_MV     1250

#define GREEN 0U
#define RED   1U

/* Rows of the graph, between two lines of text with 16 rows */
#define GRAPH_TOP    18
#define GRAPH_BOTTOM 46
#define WIDTH        DT_PROP(DT_CHOSEN(zephyr_display), width)

static const struct device *const display = DEVICE_DT_GET(DT_CHOSEN(zephyr_display));
static const struct device *const adc = DEVICE_DT_GET(DT_NODELABEL(adc));
static const struct device *const comparator = DEVICE_DT_GET(DT_NODELABEL(comparator));
static const struct device *const dac = DEVICE_DT_GET(DT_NODELABEL(dac));
static const struct device *const leds = DEVICE_DT_GET(DT_NODELABEL(led_outputs));
static const struct device *const sensor = DEVICE_DT_GET(DT_NODELABEL(die_temp));

struct reading {
	int16_t mv;
	bool above;
};

/* The oldest reading is at the position of the next one */
static struct reading readings[WIDTH];
static size_t next;
static size_t count;

static atomic_t edges;

static void comparator_changed(const struct device *dev, void *user_data)
{
	atomic_inc(&edges);
}

static int setup(void)
{
	static const struct adc_channel_cfg adc_channel = {
		.gain = ADC_GAIN_1,
		.reference = ADC_REF_INTERNAL,
		.acquisition_time = ADC_ACQ_TIME_DEFAULT,
		.channel_id = 0,
		.input_positive = MAX22522_ADC_BUF_ADP,
	};
	static const struct dac_channel_cfg dac_channel = {.channel_id = 0, .resolution = 6};
	const struct device *const devices[] = {display, adc, comparator, dac, leds, sensor};
	int ret;

	ARRAY_FOR_EACH(devices, i) {
		if (!device_is_ready(devices[i])) {
			printk("%s is not ready\n", devices[i]->name);
			return -ENODEV;
		}
	}

	ret = adc_channel_setup(adc, &adc_channel);
	if (ret == 0) {
		ret = dac_channel_setup(dac, &dac_channel);
	}
	if (ret == 0) {
		ret = comparator_set_trigger_callback(comparator, comparator_changed, NULL);
	}
	if (ret == 0) {
		ret = comparator_set_trigger(comparator, COMPARATOR_TRIGGER_BOTH_EDGES);
	}
	if (ret == 0) {
		ret = cfb_framebuffer_init(display);
	}
	if (ret == 0) {
		ret = display_blanking_off(display);
	}
	return ret;
}

/* Rises from 0 to the maximum and falls again */
static uint32_t get_triangle(uint32_t step)
{
	step %= 2U * DAC_MAX;
	return step <= DAC_MAX ? step : 2U * DAC_MAX - step;
}

static int measure(struct reading *reading, struct sensor_value *temperature)
{
	int16_t sample;
	const struct adc_sequence sequence = {
		.channels = BIT(0),
		.buffer = &sample,
		.buffer_size = sizeof(sample),
		.resolution = ADC_RESOLUTION,
	};
	int32_t mv;
	int ret;

	ret = adc_read(adc, &sequence);
	if (ret != 0) {
		return ret;
	}
	mv = sample;
	ret = adc_raw_to_millivolts(ADC_REF_MV, ADC_GAIN_1, ADC_RESOLUTION, &mv);
	if (ret != 0) {
		return ret;
	}
	reading->mv = (int16_t)mv;

	ret = comparator_get_output(comparator);
	if (ret < 0) {
		return ret;
	}
	reading->above = ret == 1;

	ret = sensor_sample_fetch(sensor);
	if (ret != 0) {
		return ret;
	}
	return sensor_channel_get(sensor, SENSOR_CHAN_DIE_TEMP, temperature);
}

static int show_leds(bool above)
{
	int ret = led_set_brightness(leds, GREEN, above ? 100U : 0U);

	return ret != 0 ? ret : led_set_brightness(leds, RED, above ? 0U : 100U);
}

static int draw_graph(void)
{
	int ret = 0;

	for (size_t i = 0U; i < count && ret == 0; i++) {
		const struct reading *reading = &readings[(next + WIDTH - count + i) % WIDTH];
		int32_t mv = CLAMP(reading->mv, 0, ADC_MAX_MV);
		struct cfb_position position = {
			.x = WIDTH - count + i,
			.y = GRAPH_BOTTOM - mv * (GRAPH_BOTTOM - GRAPH_TOP - 2) / ADC_MAX_MV,
		};

		ret = cfb_draw_point(display, &position);
		if (ret == 0 && reading->above) {
			position.y = GRAPH_TOP;
			ret = cfb_draw_point(display, &position);
		}
	}
	return ret;
}

static int draw(const struct reading *reading, const struct sensor_value *temperature)
{
	int64_t tenths = sensor_value_to_milli(temperature) / 100;
	char text[16];
	int ret;

	ret = cfb_framebuffer_clear(display, false);
	if (ret == 0) {
		(void)snprintf(text, sizeof(text), "%d.%d C CMP %d", (int)(tenths / 10),
			       (int)(tenths < 0 ? -tenths : tenths) % 10, reading->above ? 1 : 0);
		ret = cfb_draw_text(display, text, 0, 0);
	}
	if (ret == 0) {
		ret = draw_graph();
	}
	if (ret == 0) {
		(void)snprintf(text, sizeof(text), "ADC %4d mV", reading->mv);
		ret = cfb_draw_text(display, text, 0, 48);
	}
	return ret != 0 ? ret : cfb_framebuffer_finalize(display);
}

int main(void)
{
	struct sensor_value temperature;
	int ret = setup();

	for (uint32_t n = 0U; ret == 0; n++) {
		struct reading *reading = &readings[next];
		int64_t start = k_uptime_get();
		uint32_t value = get_triangle(n / 2U);
		uint32_t duration;

		ret = dac_write_value(dac, 0, value);
		if (ret == 0) {
			/* The output has a high resistance, so it needs time to settle */
			k_sleep(K_MSEC(2));
			ret = measure(reading, &temperature);
		}
		if (ret == 0) {
			ret = show_leds(reading->above);
		}
		if (ret == 0) {
			next = (next + 1U) % WIDTH;
			count = MIN(count + 1U, WIDTH);
			ret = draw(reading, &temperature);
		}
		duration = (uint32_t)(k_uptime_get() - start);
		if (ret == 0) {
			printk("DAC %u ADC %d mV CMP %d edges %ld temperature %d.%02d time %u ms\n",
			       value, reading->mv, reading->above ? 1 : 0, (long)atomic_get(&edges),
			       temperature.val1, temperature.val2 / 10000, duration);
		}
		k_sleep(K_MSEC(duration < INTERVAL_MS ? INTERVAL_MS - duration : 0));
	}
	printk("Error %d\n", ret);

	return 0;
}
