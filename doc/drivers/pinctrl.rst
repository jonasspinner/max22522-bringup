.. _driver-pinctrl:

Pin control
###########

Most pins have alternate functions, for example I2C, SPI and PWM. The driver selects them and the pull resistors, as
described in the devicetree.

Zephyr driver ``drivers/pinctrl/pinctrl_max22522.c``, devicetree binding ``adi,max22522-pinctrl``.

Exposed hardware capabilities
*****************************

.. claims::

   - The alternate functions of the pins, for example I2C, SPI and PWM. :case:`gpio.test_pinctrl`
     :test:`test_i2c.test_register_read` :test:`test_spi.test_signals` :test:`test_pwm.test_signal`
   - Pull-up and pull-down resistors. :case:`gpio.test_pinctrl`

Hardware limitations
********************

.. claims::

   - Every function has a fixed pin. If several functions of a pin are enabled, the hardware selects one by its
     priority. :cite:`gpio-priority-rm`

Test setup
**********

A test on the chip applies two states to GPIO1_3 and GPIO1_5 and compares the registers. The tests of the
:ref:`I2C <driver-i2c>`, :ref:`SPI <driver-spi>` and :ref:`PWM <driver-pwm>` drivers show with signals that the
alternate functions work.

Tests
*****

.. driver-tests:: pinctrl
   :only: gpio.test_pinctrl

Not tested:

- Alternate functions for IO-Link and the external clock.
- Which function wins if several are enabled.

Reproduce
*********

.. driver-reproduce:: pinctrl
   :only: gpio.test_pinctrl
