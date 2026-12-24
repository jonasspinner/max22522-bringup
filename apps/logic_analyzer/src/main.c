/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Logic analyzer and signal source on port E of a Nucleo H563ZI.
 *
 * TIM6 paces GPDMA2, which copies the input register of the port to SRAM3.
 * TIM1 generates a PWM signal on PE9, TIM4 counts rising edges on PE0. SPI4 is an SPI target on PE2
 * (SCK), PE5 (MISO), and PE6 (MOSI), with any other pin as chip select.
 *
 * DAC1 generates a voltage on PA5, which ADC1 measures at the same pin.
 */

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include <zephyr/drivers/adc.h>
#include <zephyr/drivers/dac.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/sensor.h>
#include <zephyr/kernel.h>
#include <zephyr/shell/shell.h>
#include <zephyr/sys/barrier.h>

#include <stm32_ll_bus.h>
#include <stm32_ll_dac.h>
#include <stm32_ll_gpio.h>
#include <stm32_ll_spi.h>
#include <stm32_ll_tim.h>

#define TIMER_HZ    CONFIG_SYS_CLOCK_HW_CYCLES_PER_SEC
#define BUFFER      ((uint16_t *)DT_REG_ADDR(DT_NODELABEL(sram3)))
#define MAX_SAMPLES (DT_REG_SIZE(DT_NODELABEL(sram3)) / sizeof(uint16_t))
/* The DMA block size is a 16 bit number of bytes */
#define BLOCK_SAMPLES 32000
#define MAX_BLOCKS    DIV_ROUND_UP(MAX_SAMPLES, BLOCK_SAMPLES)
#define TIM6_UP_REQUEST 4

/*
 * Measured limits. The DMA cannot keep up with 80 MHz. Between two blocks, it loses samples
 * at 48 MHz, too few to be noticed by the duration of the capture.
 */
#define MIN_DIVIDER        4
#define MIN_DIVIDER_BLOCKS 12

#define PWM_PIN     LL_GPIO_PIN_9
#define COUNTER_PIN LL_GPIO_PIN_0

#define SPI_PINS        (LL_GPIO_PIN_2 | LL_GPIO_PIN_5 | LL_GPIO_PIN_6)
#define SPI_MISO        LL_GPIO_PIN_5
#define SPI_MAX_BYTES   1024
#define SPI_REPLY(i)    ((uint8_t)((i) * 7 + 0x3c))

/* The maximum input voltage of ADP and ADN of the MAX22522 */
#define VOLTAGE_MAX_MV     1800
#define VOLTAGE_RESOLUTION 12

struct dma_node {
	uint32_t cbr1;
	uint32_t cdar;
	uint32_t cllr;
};

static const struct device *const port = DEVICE_DT_GET(DT_NODELABEL(gpioe));
/* Linked nodes have to be in the same 64 kB */
static struct dma_node nodes[MAX_BLOCKS] __aligned(256);

static const struct dac_dt_spec voltage_output =
	DAC_DT_SPEC_GET_BY_NAME(DT_PATH(zephyr_user), output);
static const struct adc_dt_spec voltage_input =
	ADC_DT_SPEC_GET_BY_NAME(DT_PATH(zephyr_user), input);
static const struct device *const supply = DEVICE_DT_GET(DT_NODELABEL(vref));

/* One period of the sine at PA5. The timer adds a step to the phase, its top bits are the index */
static uint16_t sine_values[256];
static uint32_t sine_phase;
static uint32_t sine_step;
static struct k_timer sine_timer;

static uint32_t captured;
static uint32_t captured_hz;

static uint32_t counter_total;
static uint16_t counter_last;
static uint32_t counter_start;
static bool counter_running;
static struct k_timer counter_timer;

static int parse(const struct shell *sh, const char *arg, uint32_t min, uint32_t max, uint32_t *out)
{
	int err = 0;
	unsigned long value = shell_strtoul(arg, 0, &err);

	if (err != 0 || value < min || value > max) {
		shell_error(sh, "error: %s is not in %u..%u", arg, min, max);
		return -EINVAL;
	}
	*out = value;
	return 0;
}

static void dma_prepare(uint32_t samples)
{
	DMA_Channel_TypeDef *ch = GPDMA2_Channel0;
	uint32_t blocks = DIV_ROUND_UP(samples, BLOCK_SAMPLES);

	/* A capture without a trigger leaves the channel enabled, which only a suspend allows to reset */
	if ((ch->CCR & DMA_CCR_EN) != 0U) {
		ch->CCR |= DMA_CCR_SUSP;
		while ((ch->CSR & DMA_CSR_SUSPF) == 0U) {
		}
	}
	ch->CCR = DMA_CCR_RESET;
	while ((ch->CCR & DMA_CCR_RESET) != 0U) {
	}
	ch->CFCR = 0x7f00;

	for (uint32_t i = 0; i < blocks; i++) {
		uint32_t n = MIN(samples - i * BLOCK_SAMPLES, BLOCK_SAMPLES);

		nodes[i].cbr1 = n * sizeof(uint16_t);
		nodes[i].cdar = (uint32_t)&BUFFER[i * BLOCK_SAMPLES];
		nodes[i].cllr = 0;
		if (i + 1 < blocks) {
			nodes[i].cllr = DMA_CLLR_UB1 | DMA_CLLR_UDA | DMA_CLLR_ULL |
					((uint32_t)&nodes[i + 1] & DMA_CLLR_LA);
		}
	}
	barrier_dsync_fence_full();

	/* Half words, read through port 0 and written through port 1 */
	ch->CTR1 = (1U << DMA_CTR1_SDW_LOG2_Pos) | (1U << DMA_CTR1_DDW_LOG2_Pos) | DMA_CTR1_DINC |
		   DMA_CTR1_DAP;
	/* Transfer complete is set at the end of the last block */
	ch->CTR2 = (TIM6_UP_REQUEST << DMA_CTR2_REQSEL_Pos) | DMA_CTR2_TCEM;
	ch->CSAR = (uint32_t)&GPIOE->IDR;
	ch->CLBAR = (uint32_t)nodes & DMA_CLBAR_LBA;
	ch->CBR1 = nodes[0].cbr1;
	ch->CDAR = nodes[0].cdar;
	ch->CLLR = nodes[0].cllr;
}

static struct gpio_callback follow_callback;
static gpio_pin_t follow_pin;
/* Value of the DAC while the pin is high, 0 if this is not used */
static uint32_t follow_value;

/* Called in the loops of a capture too, because it disables the interrupts */
static inline void follow_poll(void)
{
	if (follow_value != 0) {
		LL_DAC_ConvertData12RightAligned(
			DAC1, LL_DAC_CHANNEL_2,
			LL_GPIO_IsInputPinSet(GPIOE, BIT(follow_pin)) ? follow_value : 0);
	}
}

static void follow_update(const struct device *dev, struct gpio_callback *cb, uint32_t pins)
{
	follow_poll();
}

/* la capture <rate> <samples> [<pin> rise|fall <timeout ms>] */
static int cmd_capture(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t rate, samples, divider, start, cycles, expected, limit;
	uint32_t pin = 0, timeout = 0;
	bool rise = false, triggered = true;
	unsigned int key;

	if (parse(sh, argv[1], 4000, TIMER_HZ, &rate) != 0 ||
	    parse(sh, argv[2], 1, MAX_SAMPLES, &samples) != 0) {
		return -EINVAL;
	}
	if (argc > 3) {
		if (argc != 6 || parse(sh, argv[3], 0, 15, &pin) != 0 ||
		    parse(sh, argv[5], 1, 5000, &timeout) != 0) {
			return -EINVAL;
		}
		rise = strcmp(argv[4], "rise") == 0;
	}
	divider = DIV_ROUND_CLOSEST(TIMER_HZ, rate);
	expected = samples * divider;
	if (divider < (samples > BLOCK_SAMPLES ? MIN_DIVIDER_BLOCKS : MIN_DIVIDER)) {
		shell_error(sh, "error: rate too high, the limit is %u for %u samples and %u above",
			    TIMER_HZ / MIN_DIVIDER, BLOCK_SAMPLES, TIMER_HZ / MIN_DIVIDER_BLOCKS);
		return -EINVAL;
	}
	if ((uint64_t)samples * divider > 5ULL * TIMER_HZ) {
		shell_error(sh, "error: longer than 5 s");
		return -EINVAL;
	}

	captured = 0;
	dma_prepare(samples);
	LL_TIM_DisableCounter(TIM6);
	LL_TIM_SetPrescaler(TIM6, 0);
	LL_TIM_SetAutoReload(TIM6, divider - 1);
	LL_TIM_GenerateEvent_UPDATE(TIM6);
	LL_TIM_ClearFlag_UPDATE(TIM6);
	LL_TIM_EnableDMAReq_UPDATE(TIM6);

	key = irq_lock();
	GPDMA2_Channel0->CCR = DMA_CCR_EN;
	start = DWT->CYCCNT;
	if (timeout != 0) {
		uint32_t mask = BIT(pin), idle = rise ? 0 : mask, active = mask ^ idle;

		limit = timeout * (TIMER_HZ / 1000);
		while ((GPIOE->IDR & mask) != idle && DWT->CYCCNT - start < limit) {
			follow_poll();
		}
		while ((GPIOE->IDR & mask) != active && DWT->CYCCNT - start < limit) {
			follow_poll();
		}
		triggered = DWT->CYCCNT - start < limit;
	}
	start = DWT->CYCCNT;
	limit = expected * 2U + TIMER_HZ / 1000;
	if (triggered) {
		LL_TIM_EnableCounter(TIM6);
		while ((GPDMA2_Channel0->CSR & (DMA_CSR_TCF | DMA_CSR_DTEF | DMA_CSR_ULEF)) == 0 &&
		       DWT->CYCCNT - start < limit) {
			follow_poll();
		}
	}
	cycles = DWT->CYCCNT - start;
	irq_unlock(key);
	LL_TIM_DisableCounter(TIM6);
	LL_TIM_DisableDMAReq_UPDATE(TIM6);

	if (!triggered) {
		shell_error(sh, "error: no trigger");
		return -ETIMEDOUT;
	}
	if ((GPDMA2_Channel0->CSR & DMA_CSR_TCF) == 0) {
		shell_error(sh, "error: DMA status 0x%08x", GPDMA2_Channel0->CSR);
		return -EIO;
	}
	/* A sample that the DMA misses makes the capture one period longer */
	if (cycles > expected + divider / 2 + 100) {
		shell_error(sh, "error: samples lost, %u cycles instead of %u", cycles, expected);
		return -EOVERFLOW;
	}
	captured = samples;
	captured_hz = TIMER_HZ / divider;
	shell_print(sh, "rate %u.%03u samples %u cycles %u expected %u", captured_hz,
		    (uint32_t)((uint64_t)(TIMER_HZ % divider) * 1000 / divider), samples, cycles,
		    expected);
	return 0;
}

/* Print the first sample and every change after it */
static int cmd_dump(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t mask = 0xffff, changes = 0;

	if (argc > 1 && parse(sh, argv[1], 1, 0xffff, &mask) != 0) {
		return -EINVAL;
	}
	for (uint32_t i = 0; i < captured; i++) {
		if (i == 0 || ((BUFFER[i] ^ BUFFER[i - 1]) & mask) != 0) {
			shell_print(sh, "%u %x", i, BUFFER[i] & mask);
			changes++;
		}
	}
	shell_print(sh, "end %u", changes);
	return 0;
}

/* la pin <pin> in|up|down|0|1|od0|od1 */
static int cmd_pin(const struct shell *sh, size_t argc, char **argv)
{
	static const struct {
		const char *name;
		gpio_flags_t flags;
	} modes[] = {
		{"in", GPIO_INPUT},
		{"up", GPIO_INPUT | GPIO_PULL_UP},
		{"down", GPIO_INPUT | GPIO_PULL_DOWN},
		{"0", GPIO_OUTPUT_LOW | GPIO_INPUT},
		{"1", GPIO_OUTPUT_HIGH | GPIO_INPUT},
		{"od0", GPIO_OUTPUT_LOW | GPIO_OPEN_DRAIN | GPIO_INPUT},
		{"od1", GPIO_OUTPUT_HIGH | GPIO_OPEN_DRAIN | GPIO_INPUT},
	};
	uint32_t pin;

	if (parse(sh, argv[1], 0, 15, &pin) != 0) {
		return -EINVAL;
	}
	ARRAY_FOR_EACH(modes, i) {
		if (strcmp(argv[2], modes[i].name) == 0) {
			return gpio_pin_configure(port, pin, modes[i].flags);
		}
	}
	shell_error(sh, "error: unknown mode %s", argv[2]);
	return -EINVAL;
}

static int cmd_read(const struct shell *sh, size_t argc, char **argv)
{
	shell_print(sh, "port %04x", GPIOE->IDR & 0xffff);
	return 0;
}

/* la pwm <period> <pulse>, both in cycles of the timer clock. PE9 stays in use until "la pin 9" */
static int cmd_pwm(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t period, pulse;

	if (parse(sh, argv[1], 2, 65536, &period) != 0 ||
	    parse(sh, argv[2], 0, period, &pulse) != 0) {
		return -EINVAL;
	}
	LL_TIM_DisableCounter(TIM1);
	LL_TIM_SetPrescaler(TIM1, 0);
	LL_TIM_SetAutoReload(TIM1, period - 1);
	LL_TIM_OC_SetCompareCH1(TIM1, pulse);
	LL_TIM_OC_SetMode(TIM1, LL_TIM_CHANNEL_CH1, LL_TIM_OCMODE_PWM1);
	LL_TIM_CC_EnableChannel(TIM1, LL_TIM_CHANNEL_CH1);
	LL_TIM_EnableAllOutputs(TIM1);
	LL_TIM_GenerateEvent_UPDATE(TIM1);
	LL_GPIO_SetAFPin_8_15(GPIOE, PWM_PIN, LL_GPIO_AF_1);
	LL_GPIO_SetPinSpeed(GPIOE, PWM_PIN, LL_GPIO_SPEED_FREQ_HIGH);
	LL_GPIO_SetPinOutputType(GPIOE, PWM_PIN, LL_GPIO_OUTPUT_PUSHPULL);
	LL_GPIO_SetPinMode(GPIOE, PWM_PIN, LL_GPIO_MODE_ALTERNATE);
	LL_TIM_EnableCounter(TIM1);
	shell_print(sh, "clock %u", TIMER_HZ);
	return 0;
}

static void counter_update(struct k_timer *timer)
{
	uint16_t now = LL_TIM_GetCounter(TIM4);

	counter_total += (uint16_t)(now - counter_last);
	counter_last = now;
}

/* la count start|stop, rising edges on PE0. The pulls of the pin are kept. */
static int cmd_count(const struct shell *sh, size_t argc, char **argv)
{
	if (strcmp(argv[1], "start") == 0) {
		LL_GPIO_SetAFPin_0_7(GPIOE, COUNTER_PIN, LL_GPIO_AF_2);
		LL_GPIO_SetPinMode(GPIOE, COUNTER_PIN, LL_GPIO_MODE_ALTERNATE);
		LL_TIM_DisableCounter(TIM4);
		LL_TIM_SetPrescaler(TIM4, 0);
		LL_TIM_SetAutoReload(TIM4, 0xffff);
		LL_TIM_GenerateEvent_UPDATE(TIM4);
		LL_TIM_ConfigETR(TIM4, LL_TIM_ETR_POLARITY_NONINVERTED, LL_TIM_ETR_PRESCALER_DIV1,
				 LL_TIM_ETR_FILTER_FDIV1);
		LL_TIM_EnableExternalClock(TIM4);
		counter_total = 0;
		counter_last = 0;
		counter_start = DWT->CYCCNT;
		LL_TIM_EnableCounter(TIM4);
		counter_running = true;
		/* The 16 bit counter must not overflow twice between two updates */
		k_timer_start(&counter_timer, K_MSEC(1), K_MSEC(1));
		return 0;
	}
	if (strcmp(argv[1], "stop") == 0 && counter_running) {
		uint32_t cycles;
		unsigned int key;

		k_timer_stop(&counter_timer);
		key = irq_lock();
		counter_update(NULL);
		cycles = DWT->CYCCNT - counter_start;
		irq_unlock(key);
		LL_TIM_DisableCounter(TIM4);
		counter_running = false;
		LL_GPIO_SetPinMode(GPIOE, COUNTER_PIN, LL_GPIO_MODE_INPUT);
		shell_print(sh, "edges %u cycles %u clock %u", counter_total, cycles, TIMER_HZ);
		return 0;
	}
	shell_error(sh, "error: start or stop");
	return -EINVAL;
}

/* la pull <pin> up|down, without changing the mode of the pin */
static int cmd_pull(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t pin;

	if (parse(sh, argv[1], 0, 15, &pin) != 0) {
		return -EINVAL;
	}
	LL_GPIO_SetPinPull(GPIOE, BIT(pin),
			   strcmp(argv[2], "up") == 0 ? LL_GPIO_PULL_UP : LL_GPIO_PULL_DOWN);
	return 0;
}

static void spi_pins(uint32_t mode)
{
	static const uint32_t pins[] = {LL_GPIO_PIN_2, LL_GPIO_PIN_5, LL_GPIO_PIN_6};

	ARRAY_FOR_EACH(pins, i) {
		LL_GPIO_SetAFPin_0_7(GPIOE, pins[i], LL_GPIO_AF_5);
		LL_GPIO_SetPinSpeed(GPIOE, pins[i], LL_GPIO_SPEED_FREQ_HIGH);
		LL_GPIO_SetPinMode(GPIOE, pins[i], mode);
	}
}

/*
 * la spi <mode> <bytes> <chip select pin> <timeout ms>
 *
 * Answer one transfer with the bytes of SPI_REPLY() and print the received ones. It ends with the chip
 * select, also if it is shorter or longer.
 */
static int cmd_spi(const struct shell *sh, size_t argc, char **argv)
{
	static uint8_t received[SPI_MAX_BYTES];
	uint32_t mode, bytes, pin, timeout, start, limit;
	uint32_t sent = 0, count = 0, errors;
	bool selected = false;
	unsigned int key;

	if (parse(sh, argv[1], 0, 3, &mode) != 0 ||
	    parse(sh, argv[2], 1, SPI_MAX_BYTES, &bytes) != 0 ||
	    parse(sh, argv[3], 0, 15, &pin) != 0 || parse(sh, argv[4], 1, 5000, &timeout) != 0) {
		return -EINVAL;
	}

	LL_SPI_Disable(SPI4);
	LL_SPI_SetMode(SPI4, LL_SPI_MODE_SLAVE);
	LL_SPI_SetTransferDirection(SPI4, LL_SPI_FULL_DUPLEX);
	LL_SPI_SetDataWidth(SPI4, LL_SPI_DATAWIDTH_8BIT);
	LL_SPI_SetFIFOThreshold(SPI4, LL_SPI_FIFO_TH_01DATA);
	LL_SPI_SetClockPolarity(SPI4, (mode & 2) ? LL_SPI_POLARITY_HIGH : LL_SPI_POLARITY_LOW);
	LL_SPI_SetClockPhase(SPI4, (mode & 1) ? LL_SPI_PHASE_2EDGE : LL_SPI_PHASE_1EDGE);
	LL_SPI_SetNSSMode(SPI4, LL_SPI_NSS_SOFT);
	LL_SPI_SetInternalSSLevel(SPI4, LL_SPI_SS_LEVEL_HIGH);
	LL_SPI_SetTransferSize(SPI4, 0);
	spi_pins(LL_GPIO_MODE_ALTERNATE);
	LL_SPI_Enable(SPI4);

	key = irq_lock();
	start = DWT->CYCCNT;
	limit = timeout * (TIMER_HZ / 1000);
	while (LL_SPI_IsActiveFlag_TXP(SPI4) && sent < 4) {
		LL_SPI_TransmitData8(SPI4, SPI_REPLY(sent));
		sent++;
	}
	while (DWT->CYCCNT - start < limit) {
		if ((GPIOE->IDR & BIT(pin)) == 0) {
			LL_SPI_SetInternalSSLevel(SPI4, LL_SPI_SS_LEVEL_LOW);
			selected = true;
			break;
		}
	}
	while (selected && DWT->CYCCNT - start < limit) {
		bool active = (GPIOE->IDR & BIT(pin)) == 0;

		if (LL_SPI_IsActiveFlag_TXP(SPI4)) {
			LL_SPI_TransmitData8(SPI4, SPI_REPLY(sent));
			sent++;
		}
		if (LL_SPI_IsActiveFlag_RXP(SPI4)) {
			uint8_t value = LL_SPI_ReceiveData8(SPI4);

			if (count < bytes) {
				received[count] = value;
			}
			count++;
		} else if (!active) {
			break;
		} else {
			/* Wait for the next byte */
		}
	}
	irq_unlock(key);

	errors = SPI4->SR & (SPI_SR_OVR | SPI_SR_UDR | SPI_SR_MODF);
	LL_SPI_SetInternalSSLevel(SPI4, LL_SPI_SS_LEVEL_HIGH);
	LL_SPI_Disable(SPI4);
	SPI4->IFCR = SPI_IFCR_OVRC | SPI_IFCR_UDRC | SPI_IFCR_MODFC;
	spi_pins(LL_GPIO_MODE_INPUT);

	if (!selected) {
		shell_error(sh, "error: no chip select");
		return -ETIMEDOUT;
	}
	shell_print(sh, "bytes %u errors %x", count, errors);
	for (uint32_t i = 0; i < MIN(count, bytes); i++) {
		shell_fprintf(sh, SHELL_NORMAL, "%02x%s", received[i],
			      i % 32 == 31 || i + 1 == MIN(count, bytes) ? "\n" : "");
	}
	return 0;
}

/* la loopback <ms>: copy MOSI to MISO by software, fast enough for SCK up to about 2 MHz */
static int cmd_loopback(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t duration, start, limit;
	unsigned int key;

	if (parse(sh, argv[1], 1, 15000, &duration) != 0) {
		return -EINVAL;
	}
	LL_GPIO_SetPinSpeed(GPIOE, SPI_MISO, LL_GPIO_SPEED_FREQ_HIGH);
	LL_GPIO_SetPinMode(GPIOE, SPI_MISO, LL_GPIO_MODE_OUTPUT);
	limit = duration * (TIMER_HZ / 1000);
	key = irq_lock();
	start = DWT->CYCCNT;
	while (DWT->CYCCNT - start < limit) {
		/* PE6 to PE5, the other pins are inputs. Repeated to save the check of the time. */
		for (int i = 0; i < 16; i++) {
			GPIOE->ODR = GPIOE->IDR >> 1;
			GPIOE->ODR = GPIOE->IDR >> 1;
			GPIOE->ODR = GPIOE->IDR >> 1;
			GPIOE->ODR = GPIOE->IDR >> 1;
		}
	}
	irq_unlock(key);
	LL_GPIO_SetPinMode(GPIOE, SPI_MISO, LL_GPIO_MODE_INPUT);
	shell_print(sh, "done");
	return 0;
}

/* Measure PA5 relative to the supply voltage, which is measured with the internal reference */
static int measure_voltage(int32_t supply_uv, int32_t *uv)
{
	uint16_t sample;
	struct adc_sequence sequence = {.buffer = &sample, .buffer_size = sizeof(sample)};
	int64_t sum = 0;
	int ret = adc_sequence_init_dt(&voltage_input, &sequence);

	for (int i = 0; ret == 0 && i < 256; i++) {
		ret = adc_read_dt(&voltage_input, &sequence);
		sum += sample;
	}
	*uv = sum * supply_uv / (256LL << voltage_input.resolution);
	return ret;
}

static void output_stop(void)
{
	k_timer_stop(&sine_timer);
	if (follow_value != 0) {
		(void)gpio_pin_interrupt_configure(port, follow_pin, GPIO_INT_DISABLE);
		(void)gpio_remove_callback(port, &follow_callback);
		follow_value = 0;
	}
}

/* la follow <pin> <mV>: set PA5 to the voltage while the pin is high. Ends with la voltage. */
static int cmd_follow(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t pin, mv;
	int ret;

	if (parse(sh, argv[1], 0, 15, &pin) != 0 || parse(sh, argv[2], 1, VOLTAGE_MAX_MV, &mv) != 0) {
		return -EINVAL;
	}
	output_stop();
	follow_pin = pin;
	follow_value = mv * BIT_MASK(VOLTAGE_RESOLUTION) / 3300;
	gpio_init_callback(&follow_callback, follow_update, BIT(pin));
	ret = gpio_add_callback(port, &follow_callback);
	if (ret == 0) {
		ret = gpio_pin_interrupt_configure(port, pin, GPIO_INT_EDGE_BOTH);
	}
	if (ret != 0) {
		shell_error(sh, "error: %d", ret);
		return ret;
	}
	follow_update(port, &follow_callback, BIT(pin));
	LL_DAC_Enable(DAC1, LL_DAC_CHANNEL_2);
	return 0;
}

static void sine_update(struct k_timer *timer)
{
	LL_DAC_ConvertData12RightAligned(DAC1, LL_DAC_CHANNEL_2, sine_values[sine_phase >> 24]);
	sine_phase += sine_step;
}

/* la sine <mean mV> <amplitude mV> <Hz>: sine on PA5, until la voltage or la follow */
static int cmd_sine(const struct shell *sh, size_t argc, char **argv)
{
	uint32_t offset, amplitude, frequency;

	if (parse(sh, argv[1], 0, VOLTAGE_MAX_MV, &offset) != 0 ||
	    parse(sh, argv[2], 0, MIN(offset, VOLTAGE_MAX_MV - offset), &amplitude) != 0 ||
	    parse(sh, argv[3], 1, CONFIG_SYS_CLOCK_TICKS_PER_SEC / 20, &frequency) != 0) {
		return -EINVAL;
	}
	output_stop();
	for (size_t i = 0; i < ARRAY_SIZE(sine_values); i++) {
		float mv = offset + amplitude * sinf(2.0f * 3.14159265f * i / ARRAY_SIZE(sine_values));

		sine_values[i] = mv * BIT_MASK(VOLTAGE_RESOLUTION) / 3300;
	}
	sine_phase = 0;
	sine_step = ((uint64_t)frequency << 32) / CONFIG_SYS_CLOCK_TICKS_PER_SEC;
	sine_update(&sine_timer);
	LL_DAC_Enable(DAC1, LL_DAC_CHANNEL_2);
	k_timer_start(&sine_timer, K_TICKS(1), K_TICKS(1));
	return 0;
}

/* la voltage <mV>|off, voltage on PA5. Prints the measured voltages. */
static int cmd_voltage(const struct shell *sh, size_t argc, char **argv)
{
	struct sensor_value value;
	int32_t supply_uv, uv;
	uint32_t mv;
	int ret;

	output_stop();
	if (strcmp(argv[1], "off") == 0) {
		LL_DAC_Disable(DAC1, LL_DAC_CHANNEL_2);
		return 0;
	}
	if (parse(sh, argv[1], 0, VOLTAGE_MAX_MV, &mv) != 0) {
		return -EINVAL;
	}
	ret = sensor_sample_fetch(supply);
	if (ret == 0) {
		ret = sensor_channel_get(supply, SENSOR_CHAN_VOLTAGE, &value);
	}
	supply_uv = sensor_value_to_micro(&value);
	if (ret != 0 || !IN_RANGE(supply_uv, 3000000, 3600000)) {
		shell_error(sh, "error: supply voltage %d uV (%d)", supply_uv, ret);
		return -EIO;
	}
	/* Set the value before the output is enabled */
	ret = dac_write_value_dt(&voltage_output,
				 (uint64_t)mv * 1000 * BIT_MASK(VOLTAGE_RESOLUTION) / supply_uv);
	LL_DAC_Enable(DAC1, LL_DAC_CHANNEL_2);
	k_msleep(2);
	if (ret == 0) {
		ret = measure_voltage(supply_uv, &uv);
	}
	if (ret != 0) {
		shell_error(sh, "error: %d", ret);
		return ret;
	}
	shell_print(sh, "voltage %d uV supply %d uV", uv, supply_uv);
	return 0;
}

static int cmd_info(const struct shell *sh, size_t argc, char **argv)
{
	shell_print(sh, "logic_analyzer 1 clock %u samples %u", TIMER_HZ, (uint32_t)MAX_SAMPLES);
	return 0;
}

SHELL_STATIC_SUBCMD_SET_CREATE(la_cmds,
	SHELL_CMD_ARG(info, NULL, "Print clock and buffer size", cmd_info, 1, 0),
	SHELL_CMD_ARG(pin, NULL, "<pin> in|up|down|0|1|od0|od1", cmd_pin, 3, 0),
	SHELL_CMD_ARG(pull, NULL, "<pin> up|down, keeps the mode", cmd_pull, 3, 0),
	SHELL_CMD_ARG(read, NULL, "Read the port", cmd_read, 1, 0),
	SHELL_CMD_ARG(capture, NULL, "<rate> <samples> [<pin> rise|fall <timeout ms>]", cmd_capture,
		      3, 3),
	SHELL_CMD_ARG(dump, NULL, "[<mask>] Print the changes in the capture", cmd_dump, 1, 1),
	SHELL_CMD_ARG(pwm, NULL, "<period> <pulse> PWM on PE9, in clock cycles", cmd_pwm, 3, 0),
	SHELL_CMD_ARG(spi, NULL, "<mode> <bytes> <chip select pin> <timeout ms> SPI target", cmd_spi,
		      5, 0),
	SHELL_CMD_ARG(loopback, NULL, "<ms> Copy MOSI (PE6) to MISO (PE5)", cmd_loopback, 2, 0),
	SHELL_CMD_ARG(count, NULL, "start|stop Count rising edges on PE0", cmd_count, 2, 0),
	SHELL_CMD_ARG(follow, NULL, "<pin> <mV> Voltage on PA5 while the pin is high", cmd_follow, 3,
		      0),
	SHELL_CMD_ARG(sine, NULL, "<mean mV> <amplitude mV> <Hz> Sine on PA5", cmd_sine, 4, 0),
	SHELL_CMD_ARG(voltage, NULL, "<mV>|off Voltage on PA5", cmd_voltage, 2, 0),
	SHELL_SUBCMD_SET_END);
SHELL_CMD_REGISTER(la, &la_cmds, "Logic analyzer on port E", NULL);

int main(void)
{
	if (!adc_is_ready_dt(&voltage_input) || adc_channel_setup_dt(&voltage_input) != 0 ||
	    !dac_is_ready_dt(&voltage_output) || dac_channel_setup_dt(&voltage_output) != 0 ||
	    !device_is_ready(supply)) {
		printk("error: PA5 is not available\n");
	}
	/* The setup enables the output */
	LL_DAC_Disable(DAC1, LL_DAC_CHANNEL_2);

	LL_AHB1_GRP1_EnableClock(LL_AHB1_GRP1_PERIPH_GPDMA2);
	LL_APB1_GRP1_EnableClock(LL_APB1_GRP1_PERIPH_TIM4 | LL_APB1_GRP1_PERIPH_TIM6);
	LL_APB2_GRP1_EnableClock(LL_APB2_GRP1_PERIPH_TIM1 | LL_APB2_GRP1_PERIPH_SPI4);

	CoreDebug->DEMCR |= CoreDebug_DEMCR_TRCENA_Msk;
	DWT->CTRL |= DWT_CTRL_CYCCNTENA_Msk;

	k_timer_init(&counter_timer, counter_update, NULL);
	k_timer_init(&sine_timer, sine_update, NULL);
	for (gpio_pin_t pin = 0; pin < 16; pin++) {
		(void)gpio_pin_configure(port, pin, GPIO_INPUT);
	}
	return 0;
}
