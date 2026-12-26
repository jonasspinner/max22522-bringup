.. _driver-counter:

Counter
#######

The enhanced timer is a 32-bit counter :cite:`timer-32-bit` that runs from HCLK. The driver uses it for an alarm and
for a callback at a configurable top value.

Zephyr driver ``drivers/counter/counter_max22522.c``, devicetree binding ``adi,max22522-counter``. It uses the
enhanced timer, as the :ref:`PWM driver <driver-pwm>` does, so only one of them can be enabled.

Exposed hardware capabilities
*****************************

.. claims::

   - A 32-bit counter that counts up with HCLK. :case:`counter.test_frequency`
     :case:`registers.test_timer_counts_hclk` :cite:`timer-32-bit`
   - One alarm, at any value from the first to the last one. :case:`counter.test_alarm_at_limits`
   - A configurable top value with a callback. :case:`counter.test_top_callbacks`
     :case:`counter.test_change_top`
   - A guard period for late alarms. :case:`counter.test_late_alarm` :case:`counter_api.test_late_alarm`

Hardware that the driver does not expose
****************************************

.. claims::

   - The 16-bit counter for edges at a GPIO. :cite:`timer-event-counter`
   - A single cycle without restart. :cite:`timer-single-cycle`

Hardware limitations
********************

.. claims::

   - Stopping the counter also resets it to 0. :case:`counter.test_stop_resets`
     :case:`registers.test_timer_stop_resets`
   - There is a single compare value, so only one alarm is possible at a time. :case:`counter.test_cancel`
   - If the counter is above a new limit, it starts again from 0.
     :case:`registers.test_timer_limit_below_counter`
   - The frequency depends on HCLK, there is no other clock for the timer.
     :test:`test_registers_timer.test_clock`
   - The handler of an alarm runs :value:`counter handler_after_alarm .0f` after it.
     :case:`counter.test_alarm_latency`

Test setup
**********

All tests of the driver run on the chip without wires and compare the counter with the system clock. The
frequency of the hardware is measured by the Nucleo at GPIO1_3.

.. wiring-figure:: GPIO1_3 GND_1

Tests
*****

.. driver-tests:: counter
   :only: counter.* counter_api.* registers.test_timer_* registers_raw.test_timer_*

Reproduce
*********

.. driver-reproduce:: counter
   :only: counter.* counter_api.* registers.test_timer_* registers_raw.test_timer_*
