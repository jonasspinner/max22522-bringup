/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/* Commands for the tests in tests/hardware, in addition to those of Zephyr */

#include <stdlib.h>
#include <string.h>

#include <zephyr/drivers/adc.h>
#include <zephyr/drivers/comparator.h>
#include <zephyr/drivers/dac.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/drivers/pwm.h>
#include <zephyr/drivers/spi.h>
#include <zephyr/drivers/watchdog.h>
#include <zephyr/dt-bindings/adc/max22522-adc.h>
#include <zephyr/kernel.h>
#include <zephyr/shell/shell.h>
#include <zephyr/sys/sys_io.h>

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

#ifdef CONFIG_SPI
static const struct device *const spi = DEVICE_DT_GET(DT_NODELABEL(spi));
/* The driver only applies a configuration again if it has a different address */
static struct spi_config spi_configs[2];
static struct spi_config *spi_config = &spi_configs[0];

static int cmd_spi_config(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t mode = atoi(argv[2]);

	spi_config = spi_config == &spi_configs[0] ? &spi_configs[1] : &spi_configs[0];
	*spi_config = (struct spi_config){
		.operation = SPI_OP_MODE_CONTROLLER | SPI_WORD_SET(8) | SPI_TRANSFER_MSB |
			     ((mode & 2) != 0 ? SPI_MODE_CPOL : 0) |
			     ((mode & 1) != 0 ? SPI_MODE_CPHA : 0),
		.frequency = atoi(argv[3]),
	};

	if (atoi(argv[1]) == 1) {
		spi_config->cs.cs_is_gpio = true;
		spi_config->cs.gpio = (struct gpio_dt_spec){
			.port = banks[1],
			.pin = 0,
			.dt_flags = GPIO_ACTIVE_LOW,
		};
		return gpio_pin_configure_dt(&spi_config->cs.gpio, GPIO_OUTPUT_INACTIVE);
	}

	return 0;
}

/* Send a counter, so that no command to write reaches the EEPROM, and print the received data */
static int cmd_spi_transfer(const struct shell *sh, size_t argc, char **argv)
{
	static uint8_t data[256];
	size_t len = atoi(argv[1]);
	const struct spi_buf buf = {.buf = data, .len = len};
	const struct spi_buf_set bufs = {.buffers = &buf, .count = 1};
	int ret;

	if (len > sizeof(data) || spi_config->cs.cs_is_gpio == false) {
		shell_error(sh, "error: too long, or CS0 is selected");
		return -EINVAL;
	}
	for (size_t i = 0; i < len; i++) {
		data[i] = 0xa1 + 13 * i;
	}

	ret = spi_transceive(spi, spi_config, &bufs, &bufs);

	shell_fprintf(sh, SHELL_NORMAL, "result %d ", ret);
	for (size_t i = 0; ret == 0 && i < len; i++) {
		shell_fprintf(sh, SHELL_NORMAL, "%02x", data[i]);
	}
	shell_fprintf(sh, SHELL_NORMAL, "\n");

	return 0;
}

/* Read from the EEPROM at the current chip select */
static int cmd_spi_read(const struct shell *sh, size_t argc, char **argv)
{
	uint8_t command[] = {0x03, 0, 0, 0};
	uint8_t data[64];
	size_t len = MIN(atoi(argv[1]), sizeof(data));
	const struct spi_buf tx_buf = {.buf = command, .len = sizeof(command)};
	const struct spi_buf rx_bufs[] = {{.buf = NULL, .len = 4}, {.buf = data, .len = len}};
	const struct spi_buf_set tx = {.buffers = &tx_buf, .count = 1};
	const struct spi_buf_set rx = {.buffers = rx_bufs, .count = 2};
	int ret = spi_transceive(spi, spi_config, &tx, &rx);

	shell_fprintf(sh, SHELL_NORMAL, "result %d ", ret);
	for (size_t i = 0; ret == 0 && i < len; i++) {
		shell_fprintf(sh, SHELL_NORMAL, "%02x", data[i]);
	}
	shell_fprintf(sh, SHELL_NORMAL, "\n");

	return 0;
}

SHELL_STATIC_SUBCMD_SET_CREATE(spi_commands,
	SHELL_CMD_ARG(config, NULL, "<chip select 0|1> <mode> <frequency>", cmd_spi_config, 4, 0),
	SHELL_CMD_ARG(transfer, NULL, "<bytes>: send a pattern with chip select 1",
		      cmd_spi_transfer, 2, 0),
	SHELL_CMD_ARG(read, NULL, "<bytes>: read from the EEPROM", cmd_spi_read, 2, 0),
	SHELL_SUBCMD_SET_END);
#endif

#ifdef CONFIG_PWM
static int cmd_pwm(const struct shell *sh, size_t argc, char **argv)
{
	static const struct device *const pwm = DEVICE_DT_GET(DT_NODELABEL(pwm));
	pwm_flags_t flags = argc > 3 ? PWM_POLARITY_INVERTED : PWM_POLARITY_NORMAL;
	uint32_t period = strtoul(argv[1], NULL, 0);
	uint32_t pulse = strtoul(argv[2], NULL, 0);
	uint64_t rate = 0;
	int ret = pwm_get_cycles_per_sec(pwm, 0, &rate);

	if (ret == 0) {
		ret = pwm_set_cycles(pwm, 0, period, pulse, flags);
	}
	shell_print(sh, "result %d rate %u", ret, (uint32_t)rate);

	return 0;
}
#endif

#ifdef CONFIG_ADC
#define ADC_MAX_COUNT 256

/*
 * Read an input repeatedly. Before each reading, AGND is measured, so that the input has to settle
 * every time.
 */
static int cmd_adc(const struct shell *sh, size_t argc, char **argv)
{
	static const struct device *const adc = DEVICE_DT_GET(DT_NODELABEL(adc));
	static int16_t samples[ADC_MAX_COUNT][2];
	bool differential = strcmp(argv[2], "-") != 0;
	uint32_t count = strtoul(argv[5], NULL, 0);
	struct adc_channel_cfg agnd = {
		.gain = ADC_GAIN_1,
		.reference = ADC_REF_INTERNAL,
		.acquisition_time = ADC_ACQ_TIME_DEFAULT,
		.channel_id = 0,
		.differential = differential,
		.input_positive = MAX22522_ADC_BUF_AGND,
		.input_negative = MAX22522_ADC_AGND,
	};
	struct adc_channel_cfg input = agnd;
	const struct adc_sequence_options options = {
		.interval_us = argc > 6 ? strtoul(argv[6], NULL, 0) : 0,
		.extra_samplings = count - 1,
	};
	const struct adc_sequence sequence = {
		.options = &options,
		.channels = BIT(0) | BIT(1),
		.buffer = samples,
		.buffer_size = sizeof(samples),
		.resolution = differential ? 13 : 12,
		.oversampling = strtoul(argv[4], NULL, 0),
	};
	int ret;

	if (count == 0 || count > ADC_MAX_COUNT || !device_is_ready(adc)) {
		shell_error(sh, "error: ADC not ready or count not in 1..%u", ADC_MAX_COUNT);
		return -EINVAL;
	}

	input.channel_id = 1;
	input.input_positive = strtoul(argv[1], NULL, 0);
	input.input_negative = differential ? strtoul(argv[2], NULL, 0) : 0;
	input.acquisition_time = ADC_ACQ_TIME(ADC_ACQ_TIME_TICKS, strtoul(argv[3], NULL, 0));

	ret = adc_channel_setup(adc, &agnd);
	if (ret == 0) {
		ret = adc_channel_setup(adc, &input);
	}
	if (ret == 0) {
		ret = adc_read(adc, &sequence);
	}
	shell_print(sh, "result %d rate %u", ret, (uint32_t)sys_clock_hw_cycles_per_sec());
	for (uint32_t i = 0; ret == 0 && i < count; i++) {
		shell_fprintf(sh, SHELL_NORMAL, "%d%c", samples[i][1],
			      i % 16 == 15 || i == count - 1 ? '\n' : ' ');
	}

	return 0;
}
#endif

#ifdef CONFIG_DAC
/* Variable resistor between R3A and AGND, which has no driver */
#define R3_REG 0x40060018

/*
 * DAC_OUT is connected to ADP, which tolerates 1.8 V. Higher values are only possible with R3 as
 * load, because the output resistance of the DAC is 273 kOhm.
 */
#define DAC_MAX_UNLOADED 20

static int cmd_dac(const struct shell *sh, size_t argc, char **argv)
{
	static const struct device *const dac = DEVICE_DT_GET(DT_NODELABEL(dac));
	static const struct dac_channel_cfg channel = {.channel_id = 0, .resolution = 6};
	uint32_t value = strtoul(argv[1], NULL, 0);
	bool loaded = strcmp(argv[2], "1") == 0;
	int ret;

	if (!device_is_ready(dac) || (!loaded && value > DAC_MAX_UNLOADED)) {
		shell_error(sh, "error: DAC not ready or value above %u without R3",
			    DAC_MAX_UNLOADED);
		return -EINVAL;
	}

	if (loaded) {
		/* Position 1 is the highest resistance, about 60 kOhm */
		sys_write32(1, R3_REG);
	}
	ret = dac_channel_setup(dac, &channel);
	if (ret == 0) {
		ret = dac_write_value(dac, 0, value);
	}
	if (!loaded && ret == 0) {
		sys_write32(0, R3_REG);
	}
	shell_print(sh, "result %d", ret);

	return 0;
}
#endif

#ifdef CONFIG_WATCHDOG
/*
 * GPIO1_0 is high from the start of the watchdog until the reset, which makes it an input. GPIO1_4
 * has a short pulse before every feed.
 */
static int cmd_watchdog(const struct shell *sh, size_t argc, char **argv)
{
	static const struct device *const wdt = DEVICE_DT_GET(DT_NODELABEL(watchdog));
	const struct wdt_timeout_cfg timeout = {
		.window.min = strtoul(argv[1], NULL, 0),
		.window.max = strtoul(argv[2], NULL, 0),
		.flags = WDT_FLAG_RESET_SOC,
	};
	int ret = gpio_pin_configure(banks[0], 0, GPIO_OUTPUT_LOW);

	if (ret == 0) {
		ret = gpio_pin_configure(banks[0], 4, GPIO_OUTPUT_LOW);
	}
	if (ret == 0) {
		ret = wdt_install_timeout(wdt, &timeout);
	}
	if (ret == 0) {
		(void)gpio_pin_set_raw(banks[0], 0, 1);
		ret = wdt_setup(wdt, 0);
	}
	for (size_t i = 3; ret == 0 && i < argc; i++) {
		k_busy_wait(strtoul(argv[i], NULL, 0) * USEC_PER_MSEC);
		(void)gpio_pin_set_raw(banks[0], 4, 1);
		k_busy_wait(500);
		(void)gpio_pin_set_raw(banks[0], 4, 0);
		ret = wdt_feed(wdt, 0);
	}
	if (ret != 0) {
		shell_error(sh, "error: %d", ret);
	}

	return ret;
}
#endif

#ifdef CONFIG_COMPARATOR
static const struct device *const comparator = DEVICE_DT_GET(DT_NODELABEL(comparator));
static atomic_t comparator_count;

/* Shows the output of the comparator at GPIO1_0 */
static void comparator_handler(const struct device *dev, void *user_data)
{
	atomic_inc(&comparator_count);
	(void)gpio_pin_set_raw(banks[0], 0, comparator_get_output(dev));
}

static int cmd_comparator_read(const struct shell *sh, size_t argc, char **argv)
{
	shell_print(sh, "output %d", comparator_get_output(comparator));

	return 0;
}

static int cmd_comparator_start(const struct shell *sh, size_t argc, char **argv)
{
	enum comparator_trigger trigger;
	int ret;

	if (strcmp(argv[1], "rise") == 0) {
		trigger = COMPARATOR_TRIGGER_RISING_EDGE;
	} else if (strcmp(argv[1], "fall") == 0) {
		trigger = COMPARATOR_TRIGGER_FALLING_EDGE;
	} else {
		trigger = COMPARATOR_TRIGGER_BOTH_EDGES;
	}

	ret = gpio_pin_configure(banks[0], 0, GPIO_OUTPUT_LOW);
	if (ret == 0) {
		ret = comparator_set_trigger(comparator, trigger);
	}
	atomic_clear(&comparator_count);
	if (ret == 0) {
		ret = comparator_set_trigger_callback(comparator, comparator_handler, NULL);
	}
	if (ret != 0) {
		shell_error(sh, "error: %d", ret);
	}

	return ret;
}

static int cmd_comparator_stop(const struct shell *sh, size_t argc, char **argv)
{
	int ret = comparator_set_trigger(comparator, COMPARATOR_TRIGGER_NONE);

	if (ret == 0) {
		ret = comparator_set_trigger_callback(comparator, NULL, NULL);
	}
	if (ret != 0) {
		shell_error(sh, "error: %d", ret);
		return ret;
	}
	shell_print(sh, "count %ld", atomic_get(&comparator_count));

	return 0;
}

SHELL_STATIC_SUBCMD_SET_CREATE(comparator_commands,
	SHELL_CMD_ARG(read, NULL, "print the output", cmd_comparator_read, 1, 0),
	SHELL_CMD_ARG(start, NULL, "rise|fall|both: count edges, show the output at GPIO1_0",
		      cmd_comparator_start, 2, 0),
	SHELL_CMD_ARG(stop, NULL, "print the number of edges", cmd_comparator_stop, 1, 0),
	SHELL_SUBCMD_SET_END);
#endif

SHELL_STATIC_SUBCMD_SET_CREATE(irq_commands,
	SHELL_CMD_ARG(start, NULL, "<bank> rise|fall|both: count edges at pin 0", cmd_irq_start,
		      3, 0),
	SHELL_CMD_ARG(stop, NULL, "print the number of edges", cmd_irq_stop, 1, 0),
	SHELL_SUBCMD_SET_END);

SHELL_STATIC_SUBCMD_SET_CREATE(evkit_commands,
	IF_ENABLED(CONFIG_ADC, (SHELL_CMD_ARG(adc, NULL,
		      "<positive> <negative>|- <acquisition cycles> <oversampling> <count> "
		      "[<interval us>]",
		      cmd_adc, 6, 1),))
	IF_ENABLED(CONFIG_COMPARATOR, (SHELL_CMD(comparator, &comparator_commands, "Comparator",
		      NULL),))
	IF_ENABLED(CONFIG_DAC, (SHELL_CMD_ARG(dac, NULL, "<value> 0|1: without or with R3 as load",
		      cmd_dac, 3, 0),))
	IF_ENABLED(CONFIG_I2C, (SHELL_CMD(i2c, &i2c_commands, "I2C transfers", NULL),))
	IF_ENABLED(CONFIG_SPI, (SHELL_CMD(spi, &spi_commands, "SPI transfers", NULL),))
	IF_ENABLED(CONFIG_PWM, (SHELL_CMD_ARG(pwm, NULL, "<period> <pulse> [inverted]: in cycles",
		      cmd_pwm, 3, 1),))
	IF_ENABLED(CONFIG_WATCHDOG, (SHELL_CMD_ARG(watchdog, NULL,
		      "<min ms> <max ms> [<ms until next feed>...]", cmd_watchdog, 3, 10),))
	SHELL_CMD(irq, &irq_commands, "GPIO interrupts", NULL),
	SHELL_CMD_ARG(release, NULL, "make all pins inputs", cmd_release, 1, 0),
	SHELL_CMD_ARG(square, NULL, "<bank> <pin> <half period in us> <periods>", cmd_square, 5, 0),
	SHELL_SUBCMD_SET_END);

SHELL_CMD_REGISTER(evkit, &evkit_commands, "Test commands", NULL);
