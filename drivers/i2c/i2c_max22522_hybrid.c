/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Alternative to the driver in Zephyr: transfers that the controller does not support are done by
 * software, with the pins switched to GPIO.
 */

#include <errno.h>

#include <zephyr/device.h>
#include <zephyr/drivers/clock_control.h>
#include <zephyr/drivers/gpio.h>
#include <zephyr/drivers/i2c.h>
#include <zephyr/drivers/pinctrl.h>
#include <zephyr/irq.h>
#include <zephyr/kernel.h>
#include <zephyr/logging/log.h>
#include <zephyr/sys/sys_io.h>
#include <zephyr/sys/util.h>

LOG_MODULE_REGISTER(i2c_max22522_hybrid, CONFIG_I2C_LOG_LEVEL);

#include "i2c-priv.h"
#include "i2c_bitbang.h"

#define DT_DRV_COMPAT adi_max22522_i2c_hybrid

#define PINCTRL_STATE_GPIO PINCTRL_STATE_PRIV_START

#define CLK_PRESCALE   0x00
#define CTRL           0x04
#define RX_FIFO        0x08
#define STATUS         0x0c
#define TX_FIFO        0x10
#define CMD            0x14
#define RX_NUM_BYTES   0x18
#define CLR_RX_FIFO    0x1c
#define READ_ADD_BYTES 0x20

#define CTRL_EN     BIT(7)
#define CTRL_IRQ_EN BIT(6)
#define CTRL_RESET  BIT(0)

#define STATUS_NACK BIT(7)
#define STATUS_BUSY BIT(6)
#define STATUS_ARBL BIT(5)

#define CMD_START   BIT(7)
#define CMD_STOP    BIT(6)
#define CMD_READ    BIT(5)
#define CMD_WRITE   BIT(4)
#define CMD_INT_ACK BIT(0)

#define FIFO_SIZE 32

/* Longer than a full FIFO at 100 kHz and the clock stretching that SMBus allows */
#define TRANSFER_TIMEOUT K_MSEC(100)
#define STOP_TIMEOUT_US  1000

struct i2c_max22522_hybrid_config {
	mm_reg_t base;
	const struct device *clock_dev;
	uint32_t bitrate;
	const struct pinctrl_dev_config *pinctrl;
	struct gpio_dt_spec scl;
	struct gpio_dt_spec sda;
	void (*irq_connect)(void);
};

struct i2c_max22522_hybrid_data {
	struct k_mutex lock;
	struct k_sem done;
	uint32_t dev_config;
	struct i2c_bitbang bitbang;
};

struct transfer_info {
	uint8_t num_msgs;
	uint32_t write_len;
	uint32_t read_len;
};

static void set_scl(void *context, int state)
{
	const struct i2c_max22522_hybrid_config *config = context;

	gpio_pin_set_dt(&config->scl, state);
}

static void set_sda(void *context, int state)
{
	const struct i2c_max22522_hybrid_config *config = context;

	gpio_pin_set_dt(&config->sda, state);
}

#ifdef CONFIG_I2C_GPIO_CLOCK_STRETCHING
static int get_scl(void *context)
{
	const struct i2c_max22522_hybrid_config *config = context;

	return gpio_pin_get_dt(&config->scl) != 0;
}
#endif

static int get_sda(void *context)
{
	const struct i2c_max22522_hybrid_config *config = context;

	return gpio_pin_get_dt(&config->sda) != 0;
}

static const struct i2c_bitbang_io bitbang_io = {
	.set_scl = set_scl,
#ifdef CONFIG_I2C_GPIO_CLOCK_STRETCHING
	.get_scl = get_scl,
#endif
	.set_sda = set_sda,
	.get_sda = get_sda,
};

/*
 * The controller runs a transfer from START to STOP with a single command. Its FIFOs have to hold
 * the whole transfer, because they do not report their level, and a read has to begin with a write.
 *
 * Get the length of the next transfer in the messages, or an error if the controller cannot do it.
 */
static int get_transfer(const struct i2c_msg *msgs, uint8_t num_msgs,
			struct transfer_info *transfer)
{
	bool read = false;

	*transfer = (struct transfer_info){0};

	for (uint8_t i = 0; i < num_msgs; i++) {
		bool restart = i > 0 && (msgs[i].flags & I2C_MSG_RESTART) != 0;

		if ((msgs[i].flags & I2C_MSG_ADDR_10_BITS) != 0) {
			return -ENOTSUP;
		}

		if (i2c_is_read_op(&msgs[i])) {
			if (i > 0 && !read && !restart) {
				return -EINVAL;
			}
			if (read && restart) {
				return -ENOTSUP;
			}
			read = true;
			transfer->read_len += msgs[i].len;
		} else {
			if (read && !restart) {
				return -EINVAL;
			}
			if (restart) {
				return -ENOTSUP;
			}
			transfer->write_len += msgs[i].len;
		}

		transfer->num_msgs++;
		if (i2c_is_stop_op(&msgs[i])) {
			break;
		}
	}

	if (read) {
		if (transfer->write_len == 0 || transfer->write_len > FIFO_SIZE - 2 ||
		    transfer->read_len == 0 || transfer->read_len > FIFO_SIZE) {
			return -ENOTSUP;
		}
	} else if (transfer->write_len > FIFO_SIZE - 1) {
		return -ENOTSUP;
	}

	return 0;
}

static int check_transfers(const struct i2c_msg *msgs, uint8_t num_msgs)
{
	struct transfer_info transfer;

	for (uint8_t i = 0; i < num_msgs; i += transfer.num_msgs) {
		int ret = get_transfer(&msgs[i], num_msgs - i, &transfer);

		if (ret != 0) {
			return ret;
		}
	}

	return 0;
}

static int run_transfer(const struct device *dev, const struct i2c_msg *msgs,
			const struct transfer_info *transfer, uint16_t addr)
{
	const struct i2c_max22522_hybrid_config *config = dev->config;
	struct i2c_max22522_hybrid_data *data = dev->data;
	uint32_t command = CMD_START | CMD_STOP;
	uint32_t status;

	/* The FIFOs may contain data from a failed transfer */
	sys_write32(CTRL_EN | CTRL_RESET, config->base + CTRL);
	sys_write32(CTRL_EN, config->base + CTRL);
	sys_write32(1, config->base + CLR_RX_FIFO);
	sys_write32(0, config->base + CLR_RX_FIFO);

	sys_write32(addr << 1, config->base + TX_FIFO);
	for (uint8_t i = 0; i < transfer->num_msgs; i++) {
		if (i2c_is_read_op(&msgs[i])) {
			break;
		}
		for (uint32_t j = 0; j < msgs[i].len; j++) {
			sys_write32(msgs[i].buf[j], config->base + TX_FIFO);
		}
	}

	if (transfer->read_len > 0) {
		sys_write32((addr << 1) | 1, config->base + TX_FIFO);
		sys_write32(transfer->write_len, config->base + READ_ADD_BYTES);
		sys_write32(transfer->read_len, config->base + RX_NUM_BYTES);
		command |= CMD_READ;
	} else {
		command |= CMD_WRITE;
	}

	k_sem_reset(&data->done);
	sys_write32(CTRL_EN | CTRL_IRQ_EN, config->base + CTRL);
	sys_write32(command, config->base + CMD);

	if (k_sem_take(&data->done, TRANSFER_TIMEOUT) != 0 ||
	    !WAIT_FOR((sys_read32(config->base + STATUS) & STATUS_BUSY) == 0, STOP_TIMEOUT_US,
		      k_busy_wait(1))) {
		sys_write32(CTRL_EN | CTRL_RESET, config->base + CTRL);
		sys_write32(CTRL_EN, config->base + CTRL);
		LOG_DBG("timeout at address 0x%02x", addr);
		return -ETIMEDOUT;
	}

	status = sys_read32(config->base + STATUS);

	/* Together with the command of the transfer, this bit would suppress its interrupt */
	sys_write32(CMD_INT_ACK, config->base + CMD);

	if ((status & (STATUS_NACK | STATUS_ARBL)) != 0) {
		LOG_DBG("status 0x%02x at address 0x%02x", status, addr);
		return -EIO;
	}

	for (uint8_t i = 0; i < transfer->num_msgs; i++) {
		if (!i2c_is_read_op(&msgs[i])) {
			continue;
		}
		for (uint32_t j = 0; j < msgs[i].len; j++) {
			msgs[i].buf[j] = sys_read32(config->base + RX_FIFO);
		}
	}

	return 0;
}

static int i2c_max22522_hybrid_transfer(const struct device *dev, struct i2c_msg *msgs,
					uint8_t num_msgs, uint16_t addr)
{
	const struct i2c_max22522_hybrid_config *config = dev->config;
	struct i2c_max22522_hybrid_data *data = dev->data;
	struct transfer_info transfer;
	int ret;

	for (uint8_t i = 0; i < num_msgs; i++) {
		if ((msgs[i].flags & I2C_MSG_ADDR_10_BITS) != 0) {
			return -ENOTSUP;
		}
	}

	ret = check_transfers(msgs, num_msgs);
	if (ret == -EINVAL) {
		return ret;
	}

	k_mutex_lock(&data->lock, K_FOREVER);

	if (ret == -ENOTSUP) {
		/* Both lines are released, so the change of the pin function causes no edges */
		ret = pinctrl_apply_state(config->pinctrl, PINCTRL_STATE_GPIO);
		if (ret == 0) {
			ret = i2c_bitbang_transfer(&data->bitbang, msgs, num_msgs, addr);
			(void)pinctrl_apply_state(config->pinctrl, PINCTRL_STATE_DEFAULT);
		}
	} else {
		for (uint8_t i = 0; i < num_msgs && ret == 0; i += transfer.num_msgs) {
			(void)get_transfer(&msgs[i], num_msgs - i, &transfer);
			ret = run_transfer(dev, &msgs[i], &transfer, addr);
		}
	}

	k_mutex_unlock(&data->lock);

	return ret;
}

static int i2c_max22522_hybrid_recover_bus(const struct device *dev)
{
	const struct i2c_max22522_hybrid_config *config = dev->config;
	struct i2c_max22522_hybrid_data *data = dev->data;
	int ret;

	k_mutex_lock(&data->lock, K_FOREVER);

	ret = pinctrl_apply_state(config->pinctrl, PINCTRL_STATE_GPIO);
	if (ret == 0) {
		ret = i2c_bitbang_recover_bus(&data->bitbang);
		(void)pinctrl_apply_state(config->pinctrl, PINCTRL_STATE_DEFAULT);
	}

	k_mutex_unlock(&data->lock);

	return ret;
}

static int i2c_max22522_hybrid_set_speed(const struct device *dev, uint32_t dev_config)
{
	const struct i2c_max22522_hybrid_config *config = dev->config;
	uint32_t clock_frequency;
	uint32_t frequency;
	int ret;

	if ((dev_config & I2C_MODE_CONTROLLER) == 0 || (dev_config & I2C_ADDR_10_BITS) != 0) {
		return -ENOTSUP;
	}

	switch (I2C_SPEED_GET(dev_config)) {
	case I2C_SPEED_STANDARD:
		frequency = I2C_BITRATE_STANDARD;
		break;
	case I2C_SPEED_FAST:
		frequency = I2C_BITRATE_FAST;
		break;
	case I2C_SPEED_FAST_PLUS:
		frequency = I2C_BITRATE_FAST_PLUS;
		break;
	default:
		return -ENOTSUP;
	}

	ret = clock_control_get_rate(config->clock_dev, NULL, &clock_frequency);
	if (ret != 0) {
		return ret;
	}

	sys_write32(DIV_ROUND_UP(clock_frequency, 5 * frequency) - 1, config->base + CLK_PRESCALE);

	return 0;
}

static int i2c_max22522_hybrid_configure(const struct device *dev, uint32_t dev_config)
{
	struct i2c_max22522_hybrid_data *data = dev->data;
	uint32_t software_config = dev_config;
	int ret;

	/* The software is slower than this anyway */
	if (I2C_SPEED_GET(dev_config) == I2C_SPEED_FAST_PLUS) {
		software_config &= ~I2C_SPEED_MASK;
		software_config |= I2C_SPEED_SET(I2C_SPEED_FAST);
	}

	k_mutex_lock(&data->lock, K_FOREVER);

	ret = i2c_max22522_hybrid_set_speed(dev, dev_config);
	if (ret == 0) {
		ret = i2c_bitbang_configure(&data->bitbang, software_config);
	}
	if (ret == 0) {
		data->dev_config = dev_config;
	}

	k_mutex_unlock(&data->lock);

	return ret;
}

static int i2c_max22522_hybrid_get_config(const struct device *dev, uint32_t *dev_config)
{
	struct i2c_max22522_hybrid_data *data = dev->data;

	*dev_config = data->dev_config;

	return 0;
}

static void i2c_max22522_hybrid_isr(const struct device *dev)
{
	const struct i2c_max22522_hybrid_config *config = dev->config;
	struct i2c_max22522_hybrid_data *data = dev->data;

	/* The flag is cleared after the STOP */
	sys_write32(CTRL_EN, config->base + CTRL);
	k_sem_give(&data->done);
}

static int i2c_max22522_hybrid_init(const struct device *dev)
{
	const struct i2c_max22522_hybrid_config *config = dev->config;
	struct i2c_max22522_hybrid_data *data = dev->data;
	int ret;

	k_mutex_init(&data->lock);
	k_sem_init(&data->done, 0, 1);

	if (!device_is_ready(config->clock_dev)) {
		return -ENODEV;
	}
	i2c_bitbang_init(&data->bitbang, &bitbang_io, (void *)config);

	if (!gpio_is_ready_dt(&config->scl) || !gpio_is_ready_dt(&config->sda)) {
		return -ENODEV;
	}

	ret = gpio_pin_configure_dt(&config->scl, GPIO_OUTPUT_HIGH | GPIO_INPUT);
	if (ret == 0) {
		ret = gpio_pin_configure_dt(&config->sda, GPIO_OUTPUT_HIGH | GPIO_INPUT);
	}
	if (ret == 0) {
		ret = pinctrl_apply_state(config->pinctrl, PINCTRL_STATE_DEFAULT);
	}
	if (ret == 0) {
		ret = i2c_max22522_hybrid_configure(
			dev, I2C_MODE_CONTROLLER | i2c_map_dt_bitrate(config->bitrate));
	}
	if (ret != 0) {
		return ret;
	}

	sys_write32(CTRL_EN, config->base + CTRL);
	config->irq_connect();

	return 0;
}

static DEVICE_API(i2c, i2c_max22522_hybrid_api) = {
	.configure = i2c_max22522_hybrid_configure,
	.get_config = i2c_max22522_hybrid_get_config,
	.transfer = i2c_max22522_hybrid_transfer,
	.recover_bus = i2c_max22522_hybrid_recover_bus,
#ifdef CONFIG_I2C_RTIO
	.iodev_submit = i2c_iodev_submit_fallback,
#endif
};

#define I2C_MAX22522_HYBRID_DEFINE(inst)                                                           \
	PINCTRL_DT_INST_DEFINE(inst);                                                              \
                                                                                                   \
	static void i2c_max22522_hybrid_irq_connect_##inst(void)                                   \
	{                                                                                          \
		IRQ_CONNECT(DT_INST_IRQN(inst), DT_INST_IRQ(inst, priority),                       \
			    i2c_max22522_hybrid_isr, DEVICE_DT_INST_GET(inst), 0);                 \
		irq_enable(DT_INST_IRQN(inst));                                                    \
	}                                                                                          \
                                                                                                   \
	static const struct i2c_max22522_hybrid_config i2c_max22522_hybrid_config_##inst = {       \
		.base = DT_INST_REG_ADDR(inst),                                                    \
		.clock_dev = DEVICE_DT_GET(DT_INST_CLOCKS_CTLR(inst)),                             \
		.bitrate = DT_INST_PROP(inst, clock_frequency),                                    \
		.pinctrl = PINCTRL_DT_INST_DEV_CONFIG_GET(inst),                                   \
		.scl = GPIO_DT_SPEC_INST_GET(inst, scl_gpios),                                     \
		.sda = GPIO_DT_SPEC_INST_GET(inst, sda_gpios),                                     \
		.irq_connect = i2c_max22522_hybrid_irq_connect_##inst,                             \
	};                                                                                         \
	static struct i2c_max22522_hybrid_data i2c_max22522_hybrid_data_##inst;                    \
                                                                                                   \
	I2C_DEVICE_DT_INST_DEFINE(inst, i2c_max22522_hybrid_init, NULL,                            \
				  &i2c_max22522_hybrid_data_##inst,                                \
				  &i2c_max22522_hybrid_config_##inst, POST_KERNEL,                 \
				  CONFIG_I2C_INIT_PRIORITY, &i2c_max22522_hybrid_api);

DT_INST_FOREACH_STATUS_OKAY(I2C_MAX22522_HYBRID_DEFINE)
