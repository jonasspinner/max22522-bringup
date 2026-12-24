.. _driver-gpio:

GPIO
####

Zephyr driver ``drivers/gpio/gpio_max22522.c``, devicetree binding ``adi,max22522-gpio``.

Tests
*****

.. driver-tests:: gpio
   :only: gpio.test_[!p]* gpio.test_pull gpio.test_push_pull

Not tested:

- In the automatic runs, ``tests/drivers/gpio/gpio_basic_api`` of Zephyr. It needs another wire, and passed by hand.
  :observed:`gpio-basic-api`
- The drive strength and the input thresholds.
- Other I/O supplies than 3.3 V.

Test setup
**********

The tests on the chip use the pull resistors as signal source and need no wires. For the other tests, every
pin is connected to a pin of the Nucleo, which drives or records it.

Exposed hardware capabilities
*****************************

.. claims::

   - All 12 pins as input and output, in two banks of 7 and 5 pins. :test:`test_gpio.test_output`
     :test:`test_gpio.test_input` :cite:`gpio-count-12`
   - Pull-up and pull-down resistors. :case:`gpio.test_pull`
   - Open-drain and open-source outputs, for which the driver switches the direction of the pin.
     :case:`gpio.test_open_drain` :case:`gpio.test_open_source`
   - Level interrupts at GPIO1_0 and GPIO2_0. :case:`gpio.test_level_interrupts`
   - Interrupts for the rising edge, the falling edge, or both at these pins.
     :case:`gpio.test_edge_interrupts` :test:`test_gpio.test_interrupt_count`

Hardware limitations
********************

.. claims::

   - Only pin 0 of each bank has an interrupt, and not while it is an output.
     :case:`gpio.test_interrupt_limits` :cite:`gpio-irq0`
   - The hardware only has level interrupts. The driver detects edges by waiting for the opposite level, so
     pulses that are shorter than the handler can be missed. Rates of up to 20 kHz were counted within 3 %.
     :test:`test_gpio.test_interrupt_rate`
   - The pull resistors are weak. The pull-down resistors of bank 1 have 230 kΩ to 430 kΩ. :cite:`gpio-pull-resistance`

Reproduce
*********

.. driver-reproduce:: gpio
   :only: gpio.test_[!p]* gpio.test_pull gpio.test_push_pull
