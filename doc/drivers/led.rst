.. _driver-led:

LED
###

The SoC has the two outputs LED1 and LED2. The driver turns them on and off, and lets the hardware blink them.
There is no recorded signal, because the outputs are not connected to the Nucleo.

Zephyr driver ``drivers/led/led_max22522.c``, devicetree binding ``adi,max22522-led``. The registers of the LEDs
belong to the IO-Link peripheral, but work without setting up IO-Link.

Exposed hardware capabilities
*****************************

.. claims::

   - LED1 and LED2, independently on and off. :case:`led.test_on_off` :observed:`led-visible`
   - Blinking by the hardware, with a pattern of 16 steps of 63 ms. :case:`led.test_blink`
     :observed:`led-visible` :cite:`led-step`

Hardware limitations
********************

.. claims::

   - Periods can only have 2, 4, 8 or 16 steps, so the longest one is 1008 ms. Others return ``-ENOTSUP``.
     :case:`led.test_errors` :cite:`led-step`
   - There is no brightness. Every value above 0 turns the LED on. :case:`led.test_brightness`
     :cite:`led-polarity`

Test setup
**********

The tests run on the chip without wires. They compare the registers of LED1 and LED2, because the outputs are not
connected to the Nucleo. The LEDs were checked by eye.

Tests
*****

.. driver-tests:: led

Not tested:

- The duration of the steps, which was not measured.

Reproduce
*********

.. driver-reproduce:: led
