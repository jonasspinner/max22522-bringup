/*
 * Copyright The Zephyr Project Contributors
 * SPDX-License-Identifier: Apache-2.0
 *
 * Shows all functions of the LED driver, to check the LEDs of the MAX22522EVKIT by eye: green for 3
 * s, red for 3 s, green blinks slowly for 5 s, red blinks fast for 5 s, both off for 3 s.
 */

#include <zephyr/drivers/led.h>
#include <zephyr/kernel.h>
#include <zephyr/sys/printk.h>

#define GREEN 0
#define RED   1

static void check(int ret)
{
	if (ret != 0) {
		printk("Error %d\n", ret);
	}
}

int main(void)
{
	const struct device *leds = DEVICE_DT_GET(DT_NODELABEL(led_outputs));

	while (true) {
		check(led_on(leds, GREEN));
		k_sleep(K_SECONDS(3));
		check(led_off(leds, GREEN));
		check(led_on(leds, RED));
		k_sleep(K_SECONDS(3));
		check(led_off(leds, RED));
		check(led_blink(leds, GREEN, 500, 500));
		k_sleep(K_SECONDS(5));
		check(led_off(leds, GREEN));
		check(led_blink(leds, RED, 126, 126));
		k_sleep(K_SECONDS(5));
		check(led_off(leds, RED));
		k_sleep(K_SECONDS(3));
	}
}
