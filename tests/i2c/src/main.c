/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Tests of the I2C drivers with the M24128 EEPROM of the MAX22522EVKIT, which has to be connected
 * with the shunts of J20. They write to the last two pages and erase them afterwards.
 */

#include <string.h>

#include <zephyr/drivers/i2c.h>
#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#define I2C_NODE DT_ALIAS(test_i2c)
/* The driver has the limits of the controller */
#define LIMITED  DT_NODE_HAS_COMPAT(I2C_NODE, adi_max22522_i2c)

#define EEPROM    0x50
#define EEPROM_ID 0x58
#define MISSING   0x51

#define PAGE_SIZE 64
#define TEST_ADDR (16384 - 2 * PAGE_SIZE)

static const struct device *const i2c = DEVICE_DT_GET(I2C_NODE);
static uint8_t pattern[PAGE_SIZE];
static uint8_t buffer[2 + 2 * PAGE_SIZE];

/* The EEPROM does not answer while it stores data */
static void wait_ready(void)
{
	uint8_t address[2] = {0};

	for (int i = 0; i < 20; i++) {
		if (i2c_write(i2c, address, sizeof(address), EEPROM) == 0) {
			return;
		}
		k_msleep(1);
	}
	zassert_unreachable("EEPROM does not answer");
}

static int write_eeprom(uint16_t address, const uint8_t *data, size_t len)
{
	int ret;

	buffer[0] = address >> 8;
	buffer[1] = address;
	memcpy(&buffer[2], data, len);
	ret = i2c_write(i2c, buffer, len + 2, EEPROM);
	if (ret == 0) {
		wait_ready();
	}

	return ret;
}

static int read_eeprom(uint16_t address, uint8_t *data, size_t len)
{
	uint8_t start[2] = {address >> 8, address};

	return i2c_write_read(i2c, EEPROM, start, sizeof(start), data, len);
}

static void check_id(void)
{
	uint8_t start[2] = {0};
	uint8_t id[3] = {0};

	/* Codes of the manufacturer, the I2C family, and the memory density */
	zassert_ok(i2c_write_read(i2c, EEPROM_ID, start, sizeof(start), id, sizeof(id)));
	zassert_equal(id[0], 0x20);
	zassert_equal(id[1], 0xe0);
	zassert_equal(id[2], 0x0e);
}

static void check_content(uint16_t address, const uint8_t *data, size_t len)
{
	uint8_t read[32];

	for (size_t i = 0; i < len; i += sizeof(read)) {
		size_t count = MIN(len - i, sizeof(read));

		zassert_ok(read_eeprom(address + i, read, count));
		zassert_mem_equal(read, &data[i], count, "at 0x%04x", address + i);
	}
}

/* A missing device returns -EIO */
ZTEST(i2c, test_probe)
{
	uint8_t address[2] = {0};
	struct i2c_msg msg = {.buf = address, .len = 0, .flags = I2C_MSG_WRITE | I2C_MSG_STOP};

	zassert_ok(i2c_transfer(i2c, &msg, 1, EEPROM));
	zassert_equal(i2c_transfer(i2c, &msg, 1, MISSING), -EIO);
	zassert_equal(i2c_write(i2c, address, 2, MISSING), -EIO);
	zassert_equal(i2c_write_read(i2c, MISSING, address, 2, address, 2), -EIO);
	check_id();
}

/* Read after writing the address */
ZTEST(i2c, test_register_read)
{
	check_id();
}

/* Transfers at 100 kHz, 400 kHz and 1 MHz. Higher speeds return an error. */
ZTEST(i2c, test_speeds)
{
	static const uint32_t speeds[] = {I2C_SPEED_STANDARD, I2C_SPEED_FAST, I2C_SPEED_FAST_PLUS};
	uint32_t previous;
	uint32_t config;

	zassert_ok(i2c_get_config(i2c, &previous));
	ARRAY_FOR_EACH(speeds, i) {
		int ret = i2c_configure(i2c, I2C_MODE_CONTROLLER | I2C_SPEED_SET(speeds[i]));

		if (ret == -ENOTSUP && !LIMITED) {
			continue;
		}
		zassert_ok(ret);
		zassert_ok(i2c_get_config(i2c, &config));
		zassert_equal(I2C_SPEED_GET(config), speeds[i]);
		for (int n = 0; n < 20; n++) {
			check_id();
		}
	}
	zassert_equal(i2c_configure(i2c, I2C_MODE_CONTROLLER | I2C_SPEED_SET(I2C_SPEED_HIGH)),
		      -ENOTSUP);
	zassert_ok(i2c_configure(i2c, previous));
}

/* Writes of up to 31 bytes, including the memory address */
ZTEST(i2c, test_write_lengths)
{
	/* With 2 address bytes, 29 is the longest write of the controller */
	static const uint8_t lengths[] = {1, 2, 16, 28, 29};

	ARRAY_FOR_EACH(lengths, i) {
		for (int j = 0; j < sizeof(pattern); j++) {
			pattern[j] = 7 * j + i;
		}
		zassert_ok(write_eeprom(TEST_ADDR, pattern, lengths[i]));
		check_content(TEST_ADDR, pattern, lengths[i]);
	}
}

/* Reads of 1 to 32 bytes */
ZTEST(i2c, test_read_lengths)
{
	uint8_t data[32];

	for (int i = 0; i < 32; i++) {
		pattern[i] = 0xa5 ^ (5 * i);
	}
	zassert_ok(write_eeprom(TEST_ADDR, pattern, 16));
	zassert_ok(write_eeprom(TEST_ADDR + 16, &pattern[16], 16));

	for (int len = 1; len <= 32; len++) {
		memset(data, 0, sizeof(data));
		zassert_ok(read_eeprom(TEST_ADDR, data, len));
		zassert_mem_equal(data, pattern, len, "length %d", len);
	}
}

/* A read after writing 30 bytes */
ZTEST(i2c, test_long_write_part)
{
	uint8_t data[2] = {0};

	/* A repeated START instead of STOP discards the data */
	memset(buffer, 0, sizeof(buffer));
	buffer[0] = TEST_ADDR >> 8;
	buffer[1] = TEST_ADDR & 0xff;
	zassert_ok(i2c_write_read(i2c, EEPROM, buffer, 30, data, sizeof(data)));
	check_id();
}

/* Transfers that consist of several messages */
ZTEST(i2c, test_split_messages)
{
	uint8_t address[2] = {TEST_ADDR >> 8, TEST_ADDR & 0xff};
	uint8_t data[8] = {0};
	struct i2c_msg write[] = {
		{.buf = address, .len = 2, .flags = I2C_MSG_WRITE},
		{.buf = pattern, .len = 3, .flags = I2C_MSG_WRITE},
		{.buf = &pattern[3], .len = 5, .flags = I2C_MSG_WRITE | I2C_MSG_STOP},
	};
	struct i2c_msg read[] = {
		{.buf = address, .len = 1, .flags = I2C_MSG_WRITE},
		{.buf = &address[1], .len = 1, .flags = I2C_MSG_WRITE},
		{.buf = data, .len = 8, .flags = I2C_MSG_READ | I2C_MSG_RESTART | I2C_MSG_STOP},
	};

	for (int i = 0; i < 8; i++) {
		pattern[i] = 0x31 + i;
	}
	zassert_ok(i2c_transfer(i2c, write, ARRAY_SIZE(write), EEPROM));
	wait_ready();
	zassert_ok(i2c_transfer(i2c, read, ARRAY_SIZE(read), EEPROM));
	zassert_mem_equal(data, pattern, sizeof(data));
}

/* A change of the direction without a repeated START returns an error */
ZTEST(i2c, test_direction_change)
{
	uint8_t start[2] = {0};
	uint8_t data[2];
	struct i2c_msg write_read[] = {
		{.buf = start, .len = 2, .flags = I2C_MSG_WRITE},
		{.buf = data, .len = 2, .flags = I2C_MSG_READ | I2C_MSG_STOP},
	};
	struct i2c_msg read_write[] = {
		{.buf = start, .len = 2, .flags = I2C_MSG_WRITE},
		{.buf = data, .len = 2, .flags = I2C_MSG_READ | I2C_MSG_RESTART},
		{.buf = start, .len = 2, .flags = I2C_MSG_WRITE | I2C_MSG_STOP},
	};

	/* The gpio-i2c driver does not check this */
	if (DT_NODE_HAS_COMPAT(I2C_NODE, gpio_i2c)) {
		ztest_test_skip();
	}

	zassert_equal(i2c_transfer(i2c, write_read, ARRAY_SIZE(write_read), EEPROM_ID), -EINVAL);
	zassert_equal(i2c_transfer(i2c, read_write, ARRAY_SIZE(read_write), EEPROM_ID), -EINVAL);
	check_id();
}

/* A repeated START between two writes, which the controller does not support */
ZTEST(i2c, test_write_restart_write)
{
	uint8_t start[2] = {0};
	uint8_t id[3] = {0};
	struct i2c_msg msgs[] = {
		{.buf = start, .len = 2, .flags = I2C_MSG_WRITE},
		{.buf = start, .len = 2, .flags = I2C_MSG_WRITE | I2C_MSG_RESTART},
		{.buf = id, .len = 3, .flags = I2C_MSG_READ | I2C_MSG_RESTART | I2C_MSG_STOP},
	};
	int ret = i2c_transfer(i2c, msgs, ARRAY_SIZE(msgs), EEPROM_ID);

	if (LIMITED) {
		zassert_equal(ret, -ENOTSUP);
	} else {
		zassert_ok(ret);
		zassert_equal(id[0], 0x20);
		zassert_equal(id[1], 0xe0);
	}
	check_id();
}

/* Several transfers with STOP in one call */
ZTEST(i2c, test_several_transfers)
{
	uint8_t start[2] = {0};
	uint8_t first[3] = {0};
	uint8_t second[3] = {0};
	struct i2c_msg msgs[] = {
		{.buf = start, .len = 2, .flags = I2C_MSG_WRITE},
		{.buf = first, .len = 3, .flags = I2C_MSG_READ | I2C_MSG_RESTART | I2C_MSG_STOP},
		{.buf = start, .len = 2, .flags = I2C_MSG_WRITE | I2C_MSG_RESTART},
		{.buf = second, .len = 3, .flags = I2C_MSG_READ | I2C_MSG_RESTART | I2C_MSG_STOP},
	};

	zassert_ok(i2c_transfer(i2c, msgs, ARRAY_SIZE(msgs), EEPROM_ID));
	zassert_equal(first[0], 0x20);
	zassert_mem_equal(first, second, sizeof(first));
}

/* A read that does not begin with a write, which the controller does not support */
ZTEST(i2c, test_read_without_write)
{
	uint8_t start[2] = {0};
	uint8_t id[3] = {0};
	int ret;

	zassert_ok(i2c_write(i2c, start, sizeof(start), EEPROM_ID));
	ret = i2c_read(i2c, id, sizeof(id), EEPROM_ID);
	if (LIMITED) {
		zassert_equal(ret, -ENOTSUP);
	} else {
		zassert_ok(ret);
		zassert_equal(id[0], 0x20);
		zassert_equal(id[1], 0xe0);
		zassert_equal(i2c_read(i2c, id, sizeof(id), MISSING), -EIO);
	}
	check_id();
}

/* Transfers that do not fit into the FIFOs of the controller */
ZTEST(i2c, test_long_transfers)
{
	static uint8_t data[2 * PAGE_SIZE];

	for (int i = 0; i < sizeof(pattern); i++) {
		pattern[i] = 3 * i + 1;
	}

	if (LIMITED) {
		zassert_equal(write_eeprom(TEST_ADDR, pattern, 30), -ENOTSUP);
		zassert_equal(read_eeprom(TEST_ADDR, data, 33), -ENOTSUP);
		zassert_equal(i2c_write_read(i2c, EEPROM, buffer, 31, data, 1), -ENOTSUP);
	} else {
		zassert_ok(write_eeprom(TEST_ADDR, pattern, 30));
		check_content(TEST_ADDR, pattern, 30);
		zassert_ok(write_eeprom(TEST_ADDR, pattern, PAGE_SIZE));
		zassert_ok(write_eeprom(TEST_ADDR + PAGE_SIZE, pattern, PAGE_SIZE));
		zassert_ok(read_eeprom(TEST_ADDR, data, sizeof(data)));
		zassert_mem_equal(data, pattern, PAGE_SIZE);
		zassert_mem_equal(&data[PAGE_SIZE], pattern, PAGE_SIZE);
	}
	check_id();
}

/* An unsupported transfer is refused before the ones before it are sent */
ZTEST(i2c, test_rejected_before_start)
{
	uint8_t address[2] = {TEST_ADDR >> 8, TEST_ADDR & 0xff};
	uint8_t before[4];
	uint8_t data[4] = {0x12, 0x34, 0x56, 0x78};
	struct i2c_msg msgs[] = {
		{.buf = address, .len = 2, .flags = I2C_MSG_WRITE},
		{.buf = data, .len = 4, .flags = I2C_MSG_WRITE | I2C_MSG_STOP},
		/* Not supported by the controller */
		{.buf = data, .len = 4, .flags = I2C_MSG_READ | I2C_MSG_STOP},
	};

	if (!LIMITED) {
		ztest_test_skip();
	}

	zassert_ok(read_eeprom(TEST_ADDR, before, sizeof(before)));
	zassert_equal(i2c_transfer(i2c, msgs, ARRAY_SIZE(msgs), EEPROM), -ENOTSUP);
	/* The write before it must not have happened */
	check_content(TEST_ADDR, before, sizeof(before));
}

static void *setup(void)
{
	zassert_true(device_is_ready(i2c));

	return NULL;
}

static void erase(void *fixture)
{
	ARG_UNUSED(fixture);

	memset(pattern, 0xff, sizeof(pattern));
	for (int i = 0; i < 2 * PAGE_SIZE; i += 16) {
		zassert_ok(write_eeprom(TEST_ADDR + i, pattern, 16));
	}
	check_content(TEST_ADDR, pattern, PAGE_SIZE);
	check_content(TEST_ADDR + PAGE_SIZE, pattern, PAGE_SIZE);
}

ZTEST_SUITE(i2c, NULL, setup, NULL, NULL, erase);
