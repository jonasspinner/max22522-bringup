.. _driver-pwm:

PWM
###

The enhanced timer generates a PWM signal at GPIO1_3 :cite:`timer-output`. The driver sets the period, the pulse and the
polarity in cycles of HCLK.

.. driver-example:: test_pwm.test_signal[1000-250-normal]

   A period of 1000 cycles with a pulse of 250 cycles, at 36.864 MHz.

Zephyr driver ``drivers/pwm/pwm_max22522.c``, devicetree binding ``adi,max22522-pwm``. It uses the enhanced
timer, as the :ref:`counter driver <driver-counter>` does, so only one of them can be enabled.

Exposed hardware capabilities
*****************************

.. claims::

   - One output at GPIO1_3 with 32-bit values for period and pulse, in cycles of HCLK.
     :test:`test_pwm.test_signal` :cite:`timer-output`
   - Both polarities. :test:`test_pwm.test_signal`
   - Duty cycles from 0 % to 100 %, without edges at both ends. :test:`test_pwm.test_constant`

Hardware that the driver does not expose
****************************************

.. claims::

   - The toggle output, single pulses, and the start by a GPIO. :cite:`timer-single-cycle`
     :cite:`timer-toggle`

Hardware limitations
********************

.. claims::

   - The timer cannot invert its output. The driver programs the rest of the period instead, so the signal starts
     with the other part of the period. :test:`test_pwm.test_signal`
   - A compare value of 0 still gives a pulse of one cycle. For 0 %, the driver stops the timer, whose output is
     then low. :test:`test_registers_timer.test_compare_zero`
     :test:`test_registers_timer.test_constant_levels`
   - New values apply immediately, so the period in progress can have any length.
     :test:`test_pwm.test_change`

Test setup
**********

The Nucleo records GPIO1_3 with up to 60 MHz, which resolves single cycles of HCLK. The tests from Zephyr run
on the chip and do not check the signal.

.. wiring-figure:: GPIO1_3 GND_1

Tests
*****

.. driver-tests:: pwm

Reproduce
*********

.. driver-reproduce:: pwm
