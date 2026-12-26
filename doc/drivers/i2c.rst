.. _driver-i2c:

I2C
###

The I2C controller runs a whole transfer with one command and has FIFOs of 32 bytes :cite:`i2c-fifo-depth`. The driver
supports writes, and reads that begin with a write, such as reading registers, at 100 kHz, 400 kHz and 1 MHz.

.. driver-example:: test_i2c.test_register_read[shell_i2c-100]

   Reading from the EEPROM of the MAX22522EVKIT at 100 kHz: the driver writes the address in the memory, and reads the
   data after a repeated START. S is a START, and P a STOP. The recording
   begins with the first START.

Zephyr driver ``drivers/i2c/i2c_max22522.c``, devicetree binding ``adi,max22522-i2c``.

This repository also has a hybrid driver, ``i2c_max22522_hybrid.c``, that uses software for the transfers
which the controller does not support. Its results are only on the :ref:`evidence page <evidence-test-i2c-hybrid>`.

Exposed hardware capabilities
*****************************

.. claims::

   - The speeds 100 kHz, 400 kHz and 1 MHz. The driver never exceeds them, and the measured speeds are
     :value:`test_i2c.test_register_read[shell_i2c-100] scl .0f`,
     :value:`test_i2c.test_register_read[shell_i2c-400] scl .0f` and
     :value:`test_i2c.test_register_read[shell_i2c-1000] scl .0f`.
     :test:`test_i2c.test_register_read` :case:`i2c.test_speeds`
   - Writes of up to 31 bytes. :case:`i2c.test_write_lengths`
   - Reads of up to 32 bytes after writing up to 30 bytes, with a repeated START.
     :case:`i2c.test_read_lengths` :case:`i2c.test_long_write_part`
   - An error if a device does not answer. :case:`i2c.test_probe`
     :test:`test_i2c.test_missing_device`
   - An error instead of a blocked call if a line is held low, and normal operation afterwards.
     :test:`test_i2c.test_stuck_line`

Hardware limitations
********************

.. claims::

   - One command runs a whole transfer from START to STOP. Longer transfers than the FIFOs of 32 bytes return
     ``-ENOTSUP``. :case:`i2c.test_long_transfers` :cite:`i2c-fifo-depth`
   - A read has to begin with a write. Without it, the controller stops after the address and never ends.
     :test:`test_registers_i2c.test_read_without_write` :case:`i2c.test_read_without_write`
   - A repeated START between two writes is not possible. :case:`i2c.test_write_restart_write`
   - Even without the STOP flag, the controller ends the transfer, with an additional START before the STOP.
     :test:`test_registers_i2c.test_stop_without_flag`
   - A period of SCL takes :value:`test_registers_i2c.test_scl_period smallest_delay .0f` to
     :value:`test_registers_i2c.test_scl_period largest_delay .0f` longer than calculated, so SCL is slower than
     requested. The driver subtracts 190 ns. :test:`test_registers_i2c.test_scl_period`
   - At 1 MHz, the shortest low time is
     :value:`test_i2c.test_register_read[shell_i2c-1000] shortest_low .2f`, close to the minimum of 0.5 µs of the
     I2C specification. :test:`test_i2c.test_register_read`

Test setup
**********

The device is the M24128 EEPROM of the MAX22522EVKIT, with external pull-up resistors: place all shunts of J20.
The results are from runs without the display, which hardly changes them. :observed:`i2c-display-timing` The Nucleo
records SCL and SDA and can hold them low. The tests on the chip write to the last two pages of the EEPROM, the
others only read.

.. wiring-figure:: GPIO1_1 GPIO1_2 GND_1
   :jumpers: J20

Tests
*****

.. driver-tests:: i2c
   :only: i2c.*

Not tested:

- The recovery of a bus on which a device holds SDA low. The driver does not have this function.
- 10-bit addresses and the target mode, which the driver refuses.
- The duration of the timeout, which is 100 ms in the driver.
- In the automatic runs, devices other than the EEPROM. An OLED display worked by hand. :observed:`i2c-display`

Reproduce
*********

.. driver-reproduce:: i2c
   :only: i2c.*
