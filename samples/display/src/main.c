/*
 * Copyright The Zephyr Project Contributors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Shows a frame at the border of the display, text, and the seconds since the start. The frame has
 * to be complete on all sides, otherwise the display has another controller or resolution.
 */

#include <stdio.h>

#include <zephyr/device.h>
#include <zephyr/display/cfb.h>
#include <zephyr/drivers/display.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>

static const struct device *const display = DEVICE_DT_GET(DT_CHOSEN(zephyr_display));

static int draw(uint32_t seconds, uint16_t width, uint16_t height)
{
	const struct cfb_position start = {0, 0};
	const struct cfb_position end = {width - 1, height - 1};
	char text[16];
	int ret;

	ret = cfb_framebuffer_clear(display, false);
	if (ret == 0) {
		ret = cfb_draw_rect(display, &start, &end);
	}
	if (ret == 0) {
		ret = cfb_draw_text(display, "MAX22522", 8, 8);
	}
	if (ret == 0) {
		(void)snprintf(text, sizeof(text), "%u s", seconds);
		ret = cfb_draw_text(display, text, 8, 32);
	}
	if (ret == 0) {
		ret = cfb_framebuffer_finalize(display);
	}
	return ret;
}

int main(void)
{
	struct display_capabilities capabilities;
	int ret;

	if (!device_is_ready(display)) {
		printk("The display does not answer\n");
		return 0;
	}
	display_get_capabilities(display, &capabilities);

	ret = cfb_framebuffer_init(display);
	if (ret == 0) {
		ret = display_blanking_off(display);
	}

	for (uint32_t seconds = 0U; ret == 0; seconds++) {
		int64_t start = k_uptime_get();

		ret = draw(seconds, capabilities.x_resolution, capabilities.y_resolution);
		if (seconds == 0U && ret == 0) {
			printk("First image after %u ms\n", (uint32_t)(k_uptime_get() - start));
		}
		k_sleep(K_SECONDS(1));
	}
	printk("Error %d\n", ret);

	return 0;
}
