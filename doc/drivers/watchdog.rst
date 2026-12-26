.. _driver-watchdog:

Watchdog
########

The watchdog resets the SoC if the program does not feed it in time. It can also have a lower limit, before which
feeding causes a reset.

.. driver-example:: test_watchdog.test_feed

   The timeout is 100 ms. The program sends a pulse and feeds the watchdog every 70 ms, and stops after six times. The
   watchdog resets the SoC 100 ms later, which ends the high level of the first pin.

Zephyr driver ``drivers/watchdog/wdt_max22522.c``, devicetree binding ``adi,max22522-watchdog``.

Exposed hardware capabilities
*****************************

.. claims::

   - One timeout of up to 2000 ms that resets the SoC. The reset came after
     :value:`test_watchdog.test_timeout reset_100_ms .1f` for 100 ms and
     :value:`test_watchdog.test_timeout reset_2000_ms .0f` for 2000 ms. :test:`test_watchdog.test_timeout`
   - A lower limit of the window, before which feeding causes a reset. :test:`test_watchdog.test_window`
   - Feeding and disabling. :test:`test_watchdog.test_feed`
     :case:`wdt_err.test_08b_wdt_disable_check_not_firing`

Hardware that the driver does not expose
****************************************

.. claims::

   - The lock, which prevents changes of the watchdog until the next reset. It works in the hardware.
     :test:`test_registers_watchdog.test_lock`

Hardware limitations
********************

.. claims::

   - The watchdog runs from the raw oscillator, with its tolerance. The resets came slightly early on the tested
     board. :test:`test_watchdog.test_timeout` :cite:`wdt-tick`
   - It keeps running while a debugger halts the core. The options to pause it return ``-ENOTSUP``.
     :test:`test_registers_watchdog.test_halted_core`
     :case:`wdt_err.test_06c_wdt_setup_WDT_OPT_PAUSE_HALTED_BY_DBG_not_supported`
   - The reset follows immediately, so there is no callback before it. :cite:`wdt-interrupt-text`
     :test:`test_watchdog.test_timeout`
   - There is no further reset while the status of the previous one is set. The driver clears it before it starts
     the watchdog. :test:`test_registers_watchdog.test_status_blocks_reset`
   - The timeout cannot be changed while the watchdog runs. :test:`test_registers_watchdog.test_max_while_enabled`
   - A reset by the watchdog clears its registers, except for the status.
     :test:`test_registers_watchdog.test_registers_after_reset`

Test setup
**********

The Nucleo records two pins: GPIO1_0 is high while the program runs, and GPIO1_4 has a pulse before every feed. The
program starts again after the reset, because code and data have separate parts of the RAM, see :ref:`max22522`. The
tests from Zephyr run on the chip.

.. wiring-figure:: GPIO1_0 GPIO1_4 GND_1

Tests
*****

.. driver-tests:: watchdog

Not tested:

- The timeout during sleep.

Reproduce
*********

.. driver-reproduce:: watchdog
