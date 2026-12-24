.. _driver-validation:

Driver validation
#################

What the Zephyr drivers for the MAX22522 were tested with, which parts of the hardware they expose, and which limits
the hardware has. Every statement about the hardware links to its evidence:

- a **test** that passed, with its measured values and signals,
- a quote of a **document**, RM for the reference manual and DS for the data sheet,
- or an **observation** by hand, if there is no test.

Numbers in the text come directly from the test results. There are two origins of tests:

- **Zephyr:** general tests of the driver API from the Zephyr repository. They show that a driver behaves like the
  others.
- **This repository:** tests for the MAX22522. Many of them check the signals with a second board, see
  :ref:`hardware-tests`. *Register tests* access the hardware without the driver, as evidence for its limits.

.. driver-overview::

   adc adc adc.* adc_raw.* adc_api.* adc_err.* registers.test_0_adc* registers.test_adc* registers_raw.test_0_adc* registers_raw.test_adc*
   clock_control clock_control
   comparator comparator
   counter counter counter.* counter_api.* registers.test_timer_* registers_raw.test_timer_*
   dac dac
   gpio gpio gpio.test_[!p]* gpio.test_pull gpio.test_push_pull
   hwinfo hwinfo
   i2c i2c i2c.*
   led led
   pinctrl pinctrl gpio.test_pinctrl
   pwm pwm
   sensor sensor
   spi spi spi.* spi_loopback.*
   watchdog watchdog

The table shows the number of passed (:outcome:`passed`) and skipped (:outcome:`skipped`) tests. The evidence only
contains runs without failures. A test with several variants, for example for all pins, counts once. Skipped tests
need something that the driver or the hardware does not have.

To repeat all tests, connect the boards as described in :ref:`hardware-tests` and run:

.. code-block:: console

   source .venv/bin/activate
   cd max22522-bringup/tests/hardware
   python run.py --build

Every driver page has the command for its own tests, and every test on the :ref:`evidence pages <evidence>` has the
exact build commands.

.. toctree::
   :maxdepth: 1

   adc
   clock_control
   comparator
   counter
   dac
   gpio
   hwinfo
   i2c
   led
   pinctrl
   pwm
   sensor
   spi
   watchdog
   discrepancies
