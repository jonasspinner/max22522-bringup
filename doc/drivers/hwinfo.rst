.. _driver-hwinfo:

Hardware information
####################

The driver returns the cause of the last reset. The hardware only records resets by the watchdog.
:cite:`wdt-reset-bit`

.. driver-example:: test_watchdog.test_reset_cause

   The pin is high while the program runs. The watchdog resets the SoC after 20 ms, and the driver returns this cause
   after the reset.

Zephyr driver ``drivers/hwinfo/hwinfo_max22522.c``. It uses the registers of the watchdog and has no
devicetree node of its own.

Exposed hardware capabilities
*****************************

.. claims::

   - The watchdog as cause of the last reset. It stays set until it is cleared.
     :test:`test_watchdog.test_reset_cause` :case:`hwinfo_api.test_get_reset_cause`
     :case:`hwinfo_api.test_clear_reset_cause`

Hardware that the driver does not expose
****************************************

.. claims::

   - Resets because of a clock fault, which the clock control records.
     :cite:`clock-fault-reset`

Hardware limitations
********************

.. claims::

   - The watchdog is the only cause that the hardware records. :cite:`wdt-reset-bit`
     :case:`hwinfo_api.test_get_supported_reset_cause`
   - Starting the watchdog again needs a cleared status, because the watchdog does not cause another reset
     otherwise. The driver keeps the cause that it read at the start.
     :test:`test_registers_watchdog.test_status_blocks_reset` :test:`test_watchdog.test_reset_cause`

Test setup
**********

The Nucleo records a pin that is high while the program runs, which shows the reset by the watchdog. The test
from Zephyr only passes if the last cause of a reset is still set, so it runs directly after the watchdog
tests.

.. wiring-figure:: GPIO1_0 GPIO1_4 GND_1

Tests
*****

.. driver-tests:: hwinfo

Not tested:

- A device ID. The documents do not mention one, so the driver does not have this function.

Reproduce
*********

.. driver-reproduce:: hwinfo
