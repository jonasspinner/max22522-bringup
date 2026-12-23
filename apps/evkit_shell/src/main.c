/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/* Commands for the tests in tests/hardware, in addition to those of Zephyr */

#include <stdlib.h>
#include <string.h>

#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/kernel.h>
#include <zephyr/shell/shell.h>

static const struct device *const banks[] = {
	DEVICE_DT_GET(DT_NODELABEL(gpio1)),
	DEVICE_DT_GET(DT_NODELABEL(gpio2)),
};

static struct gpio_callback callback;
static const struct device *irq_bank;
static atomic_t irq_count;
static uint32_t irq_start;

static const struct device *get_bank(const struct shell *sh, const char *arg)
{
	int bank = atoi(arg);

	if (bank < 1 || bank > ARRAY_SIZE(banks)) {
		shell_error(sh, "error: no bank %s", arg);
		return NULL;
	}

	return banks[bank - 1];
}

static void irq_handler(const struct device *dev, struct gpio_callback *cb, uint32_t pins)
{
	atomic_inc(&irq_count);
}

static int cmd_irq_start(const struct shell *sh, size_t argc, char **argv)
{
	const struct device *bank = get_bank(sh, argv[1]);
	gpio_flags_t flags;
	int ret;

	if (bank == NULL) {
		return -EINVAL;
	}
	if (irq_bank != NULL) {
		shell_error(sh, "error: already started");
		return -EBUSY;
	}

	if (strcmp(argv[2], "rise") == 0) {
		flags = GPIO_INT_EDGE_RISING;
	} else if (strcmp(argv[2], "fall") == 0) {
		flags = GPIO_INT_EDGE_FALLING;
	} else {
		flags = GPIO_INT_EDGE_BOTH;
	}

	gpio_init_callback(&callback, irq_handler, BIT(0));
	gpio_add_callback(bank, &callback);
	atomic_clear(&irq_count);
	irq_start = k_cycle_get_32();
	ret = gpio_pin_interrupt_configure(bank, 0, flags);
	if (ret != 0) {
		gpio_remove_callback(bank, &callback);
		shell_error(sh, "error: %d", ret);
		return ret;
	}
	irq_bank = bank;

	return 0;
}

static int cmd_irq_stop(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t cycles;

	if (irq_bank == NULL) {
		shell_error(sh, "error: not started");
		return -EINVAL;
	}

	gpio_pin_interrupt_configure(irq_bank, 0, GPIO_INT_DISABLE);
	cycles = k_cycle_get_32() - irq_start;
	gpio_remove_callback(irq_bank, &callback);
	irq_bank = NULL;
	shell_print(sh, "count %ld us %u", atomic_get(&irq_count), k_cyc_to_us_near32(cycles));

	return 0;
}

static int cmd_release(const struct shell *sh, size_t argc, char **argv)
{
	ARRAY_FOR_EACH(banks, i) {
		const struct gpio_driver_config *config = banks[i]->config;

		for (gpio_pin_t pin = 0; pin < 32; pin++) {
			if ((config->port_pin_mask & BIT(pin)) == 0) {
				continue;
			}

			int ret = gpio_pin_configure(banks[i], pin, GPIO_INPUT);

			if (ret != 0) {
				shell_error(sh, "error: %d", ret);
				return ret;
			}
		}
	}

	return 0;
}

/* Square wave from the busy wait, to compare the clock with the one of the Nucleo */
static int cmd_square(const struct shell *sh, size_t argc, char **argv)
{
	const struct device *bank = get_bank(sh, argv[1]);
	gpio_pin_t pin = atoi(argv[2]);
	uint32_t half_period = atoi(argv[3]);
	int ret;

	if (bank == NULL) {
		return -EINVAL;
	}

	ret = gpio_pin_configure(bank, pin, GPIO_OUTPUT_LOW);
	if (ret != 0) {
		shell_error(sh, "error: %d", ret);
		return ret;
	}

	for (int i = 2 * atoi(argv[4]); i > 0; i--) {
		gpio_pin_toggle(bank, pin);
		k_busy_wait(half_period);
	}

	return 0;
}

#ifdef CONFIG_I2C
static const struct device *const i2c = DEVICE_DT_GET(DT_ALIAS(test_i2c));

static int cmd_i2c_speed(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t speed;
	int ret;

	switch (atoi(argv[1])) {
	case 100:
		speed = I2C_SPEED_STANDARD;
		break;
	case 400:
		speed = I2C_SPEED_FAST;
		break;
	default:
		speed = I2C_SPEED_FAST_PLUS;
		break;
	}

	ret = i2c_configure(i2c, I2C_MODE_CONTROLLER | I2C_SPEED_SET(speed));
	shell_print(sh, "result %d", ret);

	return 0;
}

static int cmd_i2c_transfer(const struct shell *sh, size_t argc, char **argv)
{
	static uint8_t data[64];
	uint16_t addr = strtoul(argv[1], NULL, 16);
	size_t read_len = atoi(argv[3]);
	size_t write_len = hex2bin(argv[2], strlen(argv[2]), data, sizeof(data));
	static uint8_t result[64];
	int ret;

	if (read_len > sizeof(result)) {
		shell_error(sh, "error: too long");
		return -EINVAL;
	}

	if (read_len == 0) {
		ret = i2c_write(i2c, data, write_len, addr);
	} else if (write_len == 0) {
		ret = i2c_read(i2c, result, read_len, addr);
	} else {
		ret = i2c_write_read(i2c, addr, data, write_len, result, read_len);
	}

	shell_fprintf(sh, SHELL_NORMAL, "result %d", ret);
	for (size_t i = 0; ret == 0 && i < read_len; i++) {
		shell_fprintf(sh, SHELL_NORMAL, " %02x", result[i]);
	}
	shell_fprintf(sh, SHELL_NORMAL, "\n");

	return 0;
}

SHELL_STATIC_SUBCMD_SET_CREATE(i2c_commands,
	SHELL_CMD_ARG(speed, NULL, "100|400|1000", cmd_i2c_speed, 2, 0),
	SHELL_CMD_ARG(transfer, NULL, "<address> <hex data to write or -> <bytes to read>",
		      cmd_i2c_transfer, 4, 0),
	SHELL_SUBCMD_SET_END);
#endif

SHELL_STATIC_SUBCMD_SET_CREATE(irq_commands,
	SHELL_CMD_ARG(start, NULL, "<bank> rise|fall|both: count edges at pin 0", cmd_irq_start,
		      3, 0),
	SHELL_CMD_ARG(stop, NULL, "print the number of edges", cmd_irq_stop, 1, 0),
	SHELL_SUBCMD_SET_END);

SHELL_STATIC_SUBCMD_SET_CREATE(evkit_commands,
	IF_ENABLED(CONFIG_I2C, (SHELL_CMD(i2c, &i2c_commands, "I2C transfers", NULL),))
	SHELL_CMD(irq, &irq_commands, "GPIO interrupts", NULL),
	SHELL_CMD_ARG(release, NULL, "make all pins inputs", cmd_release, 1, 0),
	SHELL_CMD_ARG(square, NULL, "<bank> <pin> <half period in us> <periods>", cmd_square, 5, 0),
	SHELL_SUBCMD_SET_END);

SHELL_CMD_REGISTER(evkit, &evkit_commands, "Test commands", NULL);
