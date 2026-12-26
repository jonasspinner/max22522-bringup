.. _driver-spi:

SPI
###

The SPI controller sends and receives up to 16 bytes at once. The driver combines them to transfers of any length, in
all four modes and with the chip select of the controller or any GPIO.

.. driver-example:: test_spi.test_eeprom[shell_spi-1000000.0]
   :bytes: 8

   Reading from the SPI EEPROM of the MAX22522EVKIT at 1 MHz: the driver sends the command ``0x03`` and three bytes
   of the address, and the EEPROM answers with its data. Of each pair of bytes, the first one is sent at MOSI,
   and the second one is received at MISO at the same time.

Zephyr driver ``drivers/spi/spi_max22522.c``, devicetree binding ``adi,max22522-spi``.

Exposed hardware capabilities
*****************************

.. claims::

   - Host with 8-bit words, most significant bit first, in all four modes. :test:`test_spi.test_target`
     :test:`test_spi.test_signals`
   - Transfers of any length, in both directions at once, split over several buffers. :case:`spi.test_lengths`
     :case:`spi.test_buffers` :case:`spi_loopback.test_spi_complete_large_transfers`
   - SCLK of up to a quarter of HCLK, measured with
     :value:`test_spi.test_eeprom[shell_spi-10000000.0] sclk .1f 0.001 MHz`. :test:`test_spi.test_eeprom`
     :case:`spi.test_speeds_and_modes`
   - Chip select CS0 of the controller, or any GPIO. :test:`test_spi.test_eeprom` :test:`test_spi.test_signals`
   - Chip select that stays active between calls. :case:`spi.test_hold_cs`
     :case:`spi_loopback.test_spi_hold_on_cs`
   - Asynchronous transfers. :case:`spi.test_async` :case:`spi_loopback.test_spi_async_call`

Hardware that the driver does not expose
****************************************

.. claims::

   - Transfers that start with a signal of the hardware. The registers are mentioned, but not described.
     :cite:`spi-strobe`

Hardware limitations
********************

.. claims::

   - The controller transfers at most 16 bytes at once and then releases its chip select. The driver keeps CS0 active
     by changing its polarity while it is disabled. This also changes CS1, whose pin can therefore only be a GPIO.
     :test:`test_registers_spi.test_disabled_chip_select` :test:`test_spi.test_eeprom`
   - SCLK is HCLK divided by an even number from 4 to 254. Lower frequencies return an error.
     :test:`test_registers_spi.test_divider` :case:`spi.test_unsupported`
   - In modes 1 and 3, a divider of 4 loses the last bit of a transfer. The driver uses at least 6 in these modes.
     :test:`test_registers_spi.test_last_bit`
   - Peripheral mode, other word sizes, least significant bit first, half duplex, the loop mode, and an active high
     chip select of the controller return ``-ENOTSUP``. :case:`spi.test_unsupported`

Test setup
**********

Bank 2 is connected to the Nucleo and to the SPI EEPROM of the MAX22522EVKIT with the factory firmware. The Nucleo
is a target that receives and sends known data, records all lines, or copies MOSI to MISO for the loopback test of
Zephyr. The tests never send the write enable command to the EEPROM and check at the end that writing is still
disabled. The loopback limits SCLK to 2 MHz.

.. wiring-figure:: GPIO2_0 GPIO2_1 GPIO2_2 GPIO2_3 GPIO2_4 GND_2
   :jumpers: J25

Tests
*****

.. driver-tests:: spi
   :only: spi.* spi_loopback.*

Not tested:

- Transfers with DMA. The documents do not mention a DMA controller.

Reproduce
*********

.. driver-reproduce:: spi
   :only: spi.* spi_loopback.*
