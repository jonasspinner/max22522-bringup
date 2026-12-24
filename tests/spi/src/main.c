/*
 * Copyright The Zephyr Project Contributors
 *
 * SPDX-License-Identifier: Apache-2.0
 */

/*
 * Tests of the SPI drivers with the CAV25M01 EEPROM of the MAX22522EVKIT, which contains the
 * firmware of the kit. They only send the commands to read data and status and to disable writing,
 * so they cannot change it.
 */

#include <string.h>

#include <zephyr/drivers/eeprom.h>
#include <zephyr/drivers/spi.h>
#include <zephyr/kernel.h>
#include <zephyr/ztest.h>

#define EEPROM_NODE DT_NODELABEL(spi_eeprom)
#define HARDWARE    DT_NODE_HAS_COMPAT(DT_BUS(EEPROM_NODE), adi_max22522_spi)

#define READ_DATA     0x03
#define WRITE_DISABLE 0x04
#define READ_STATUS   0x05

#define STATUS_WRITE_ENABLED BIT(1)

#define OPERATION (SPI_OP_MODE_CONTROLLER | SPI_WORD_SET(8) | SPI_TRANSFER_MSB)

#define SIZE 512

static const struct device *const eeprom = DEVICE_DT_GET(EEPROM_NODE);
static const struct spi_dt_spec spec = SPI_DT_SPEC_GET(EEPROM_NODE, OPERATION);
/* Read once at a low speed */
static uint8_t reference[SIZE];
static uint8_t data[SIZE];

static int read_eeprom(const struct spi_config *config, uint32_t address, uint8_t *buf, size_t len)
{
	uint8_t command[] = {READ_DATA, address >> 16, address >> 8, address};
	const struct spi_buf tx_buf = {.buf = command, .len = sizeof(command)};
	const struct spi_buf rx_buf[] = {{.buf = NULL, .len = sizeof(command)},
					 {.buf = buf, .len = len}};
	const struct spi_buf_set tx = {.buffers = &tx_buf, .count = 1};
	const struct spi_buf_set rx = {.buffers = rx_buf, .count = ARRAY_SIZE(rx_buf)};

	return spi_transceive(spec.bus, config, &tx, &rx);
}

/* The drivers only apply a configuration again if it has a different address */
static struct spi_config *get_config(uint32_t frequency, uint32_t operation)
{
	static struct spi_config configs[10];
	static int next;
	struct spi_config *config = &configs[next];

	next = (next + 1) % ARRAY_SIZE(configs);
	*config = spec.config;
	config->frequency = frequency;
	config->operation = operation;

	return config;
}

/* The EEPROM driver of Zephyr reads the whole test area */
ZTEST(spi, test_eeprom_driver)
{
	zassert_true(device_is_ready(eeprom));
	zassert_equal(eeprom_get_size(eeprom), KB(128));
	zassert_ok(eeprom_read(eeprom, 0, data, sizeof(data)));
	zassert_mem_equal(data, reference, sizeof(data));
	zassert_equal(eeprom_write(eeprom, 0, data, 1), -EACCES);
}

/* Reads of 1 to 70 bytes */
ZTEST(spi, test_lengths)
{
	struct spi_config *config = get_config(MHZ(4), OPERATION);

	/* The controller has blocks of 16 bytes, 4 of them are the command */
	for (int len = 1; len <= 70; len++) {
		memset(data, 0xa5, sizeof(data));
		zassert_ok(read_eeprom(config, len, data, len));
		zassert_mem_equal(data, &reference[len], len, "length %d", len);
		zassert_equal(data[len], 0xa5);
	}
}

/* Reads in modes 0 and 3 with 200 kHz to 10 MHz */
ZTEST(spi, test_speeds_and_modes)
{
	static const uint32_t frequencies[] = {KHZ(200), KHZ(500), MHZ(1), MHZ(2), MHZ(3), MHZ(10)};

	/* The EEPROM supports modes 0 and 3 */
	ARRAY_FOR_EACH(frequencies, i) {
		memset(data, 0, sizeof(data));
		zassert_ok(read_eeprom(get_config(frequencies[i], OPERATION), 0, data, 256));
		zassert_mem_equal(data, reference, 256, "mode 0, %u Hz", frequencies[i]);

		memset(data, 0, sizeof(data));
		zassert_ok(read_eeprom(
			get_config(frequencies[i], OPERATION | SPI_MODE_CPOL | SPI_MODE_CPHA), 0,
			data, 256));
		zassert_mem_equal(data, reference, 256, "mode 3, %u Hz", frequencies[i]);
	}
}

/* Data that is split over several buffers, also with skipped parts */
ZTEST(spi, test_buffers)
{
	struct spi_config *config = get_config(MHZ(2), OPERATION);
	uint8_t command[] = {READ_DATA, 0};
	uint8_t address[] = {0, 1};
	const struct spi_buf tx_bufs[] = {
		{.buf = command, .len = 2}, {.buf = NULL, .len = 0}, {.buf = address, .len = 2}};
	/* Skips data in the middle, with borders inside of a block */
	const struct spi_buf rx_bufs[] = {{.buf = NULL, .len = 4},
					  {.buf = data, .len = 3},
					  {.buf = NULL, .len = 20},
					  {.buf = &data[3], .len = 30}};
	const struct spi_buf_set tx = {.buffers = tx_bufs, .count = ARRAY_SIZE(tx_bufs)};
	const struct spi_buf_set rx = {.buffers = rx_bufs, .count = ARRAY_SIZE(rx_bufs)};

	/* The spi-bitbang driver ends the transfer at the skipped data */
	if (!HARDWARE) {
		ztest_test_skip();
	}

	zassert_ok(spi_transceive(spec.bus, config, &tx, &rx));
	zassert_mem_equal(data, &reference[1], 3);
	zassert_mem_equal(&data[3], &reference[1 + 3 + 20], 30);
}

/* Chip select stays active between two calls on request */
ZTEST(spi, test_hold_cs)
{
	struct spi_config *config = get_config(MHZ(2), OPERATION | SPI_HOLD_ON_CS | SPI_LOCK_ON);
	uint8_t command[] = {READ_DATA, 0, 0, 0};
	const struct spi_buf tx_buf = {.buf = command, .len = sizeof(command)};
	const struct spi_buf rx_buf = {.buf = data, .len = 40};
	const struct spi_buf_set tx = {.buffers = &tx_buf, .count = 1};
	const struct spi_buf_set rx = {.buffers = &rx_buf, .count = 1};

	/* The EEPROM only continues if chip select stays active between the calls */
	zassert_ok(spi_write(spec.bus, config, &tx));
	zassert_ok(spi_read(spec.bus, config, &rx));
	zassert_mem_equal(data, reference, 40);
	zassert_ok(spi_read(spec.bus, config, &rx));
	zassert_mem_equal(data, &reference[40], 40);
	zassert_ok(spi_release(spec.bus, config));

	zassert_ok(read_eeprom(get_config(MHZ(2), OPERATION), 0, data, 40));
	zassert_mem_equal(data, reference, 40);
}

/* Unsupported operations and too low frequencies return an error */
ZTEST(spi, test_unsupported)
{
	static const uint32_t operations[] = {
		SPI_OP_MODE_PERIPHERAL | SPI_WORD_SET(8), SPI_WORD_SET(16),
		SPI_WORD_SET(8) | SPI_TRANSFER_LSB,       SPI_WORD_SET(8) | SPI_MODE_LOOP,
		SPI_WORD_SET(8) | SPI_HALF_DUPLEX,        SPI_WORD_SET(8) | SPI_CS_ACTIVE_HIGH,
	};

	if (!HARDWARE) {
		ztest_test_skip();
	}

	ARRAY_FOR_EACH(operations, i) {
		zassert_equal(read_eeprom(get_config(MHZ(1), operations[i]), 0, data, 4), -ENOTSUP,
			      "operation %d", i);
	}
	/* The largest divider is 254 */
	zassert_equal(read_eeprom(get_config(KHZ(50), OPERATION), 0, data, 4), -EINVAL);

	zassert_ok(read_eeprom(get_config(MHZ(1), OPERATION), 0, data, 4));
	zassert_mem_equal(data, reference, 4);
}

#ifdef CONFIG_SPI_ASYNC
static K_SEM_DEFINE(done, 0, 1);

static void callback(const struct device *dev, int result, void *userdata)
{
	*(int *)userdata = result;
	k_sem_give(&done);
}

/* Asynchronous transfer */
ZTEST(spi, test_async)
{
	struct spi_config *config = get_config(MHZ(1), OPERATION);
	uint8_t command[] = {READ_DATA, 0, 0, 0};
	const struct spi_buf tx_buf = {.buf = command, .len = sizeof(command)};
	const struct spi_buf rx_bufs[] = {{.buf = NULL, .len = 4}, {.buf = data, .len = 100}};
	const struct spi_buf_set tx = {.buffers = &tx_buf, .count = 1};
	const struct spi_buf_set rx = {.buffers = rx_bufs, .count = ARRAY_SIZE(rx_bufs)};
	int result = -1;

	zassert_ok(spi_transceive_cb(spec.bus, config, &tx, &rx, callback, &result));
	/* 104 bytes take 0.8 ms */
	zassert_equal(k_sem_take(&done, K_NO_WAIT), -EBUSY);
	zassert_ok(k_sem_take(&done, K_MSEC(100)));
	zassert_ok(result);
	zassert_mem_equal(data, reference, 100);
}
#endif

/* Duration of a long read at the highest speed */
ZTEST(spi, test_throughput)
{
	struct spi_config *config = get_config(MHZ(10), OPERATION);
	uint32_t start = k_cycle_get_32();

	zassert_ok(read_eeprom(config, 0, data, sizeof(data)));
	TC_PRINT("VALUE read_%d_bytes %u us\n", SIZE + 4,
		 k_cyc_to_us_near32(k_cycle_get_32() - start));
}

static uint8_t read_status(void)
{
	uint8_t bytes[2] = {READ_STATUS};
	const struct spi_buf buf = {.buf = bytes, .len = sizeof(bytes)};
	const struct spi_buf_set bufs = {.buffers = &buf, .count = 1};

	zassert_ok(spi_transceive(spec.bus, get_config(MHZ(1), OPERATION), &bufs, &bufs));

	return bytes[1];
}

static void *setup(void)
{
	uint8_t command = WRITE_DISABLE;
	const struct spi_buf buf = {.buf = &command, .len = 1};
	const struct spi_buf_set tx = {.buffers = &buf, .count = 1};
	uint8_t first[16];

	zassert_true(spi_is_ready_dt(&spec));
	/* A program that ran before may have enabled writing */
	zassert_ok(spi_write(spec.bus, get_config(MHZ(1), OPERATION), &tx));
	zassert_equal(read_status() & STATUS_WRITE_ENABLED, 0);
	zassert_ok(read_eeprom(get_config(KHZ(200), OPERATION), 0, reference, sizeof(reference)));
	memcpy(first, reference, sizeof(first));
	/* Without a connection, all bits would be the same */
	zassert_true(first[0] != first[1] || first[1] != first[2]);

	return NULL;
}

/*
 * No test has enabled writing to the EEPROM. The name sorts this one behind the others.
 */
ZTEST(spi, test_z_write_disabled)
{
	zassert_equal(read_status() & STATUS_WRITE_ENABLED, 0);
}

ZTEST_SUITE(spi, NULL, setup, NULL, NULL, NULL);
