.. _driver-clock_control:

Clock control
#############

The clock control selects the source and the divider of HCLK, the clock of the core and of most peripherals. The driver
sets it up as described in the devicetree and tells other drivers its frequency.

.. driver-example:: test_registers_timer.test_clock[pll_precision]

   The output of the enhanced timer with a period of 1000 cycles of HCLK. It shows
   :value:`test_registers_timer.test_clock[pll_precision] hclk .2f` with the PLL.

Zephyr driver ``drivers/clock_control/clock_control_max22522.c``, devicetree binding ``adi,max22522-clock``.

Exposed hardware capabilities
*****************************

.. claims::

   - The PLL with the precision oscillator, measured with
     :value:`test_registers_timer.test_clock[pll_precision] hclk .2f`.
     :test:`test_registers_timer.test_clock` :case:`clock_pll.test_after_boot`
   - The raw oscillator, measured with :value:`test_registers_timer.test_clock[raw] hclk .2f`.
     :test:`test_registers_timer.test_clock` :case:`clock_raw.test_after_boot`
   - A divider for HCLK from 1 to 16. The driver was tested with 2, and the hardware also with 3 and 16.
     :case:`clock_div2.test_after_boot` :test:`test_registers_timer.test_clock` :cite:`clock-divider`
   - The rate of HCLK for other drivers. :case:`clock_pll.test_after_boot` :test:`test_gpio.test_busy_wait`
   - A start from any previous configuration, also after a failed one.
     :case:`clock_pll.test_init_after_other_configuration` :case:`clock_pll.test_init_after_failed_commit`

Hardware that the driver does not expose
****************************************

.. claims::

   - The PLL with the raw oscillator as input, which works in the hardware with
     :value:`test_registers_timer.test_clock[pll_raw] hclk .2f`. It has the tolerance of the raw oscillator.
     :test:`test_registers_timer.test_clock`
   - The external clock MCLK at GPIO2_0. :cite:`clock-mclk-rm`

Hardware limitations
********************

.. claims::

   - The clock cannot be turned off, because it is the clock of the core. :case:`clock_pll.test_on_off`
   - The frequency of the raw oscillator differs between devices. It was
     :value:`test_registers_timer.test_clock[raw] hclk .2f` instead of
     :value:`test_registers_timer.test_clock[raw] nominal .2f` on the tested board.
     :test:`test_registers_timer.test_clock`
   - A system reset keeps the configuration of the previous program, so the driver always sets up the clock again.
     :test:`test_registers_clock.test_system_reset`
   - ``COMMIT`` stays set after a failed change of the clock, so waiting for it needs a limit.
     :case:`clock_pll.test_init_after_failed_commit`

Test setup
**********

The tests on the chip need no wires. They run once for each clock configuration, selected with an overlay of
``dts/overlays``. The frequency is measured by the Nucleo at the output of the enhanced timer at GPIO1_3, and
with the time of ``k_busy_wait()`` at the same pin.

.. wiring-figure:: GPIO1_3 GND_1

Tests
*****

.. driver-tests:: clock_control

Not tested:

- Dividers of the driver other than 1 and 2.
- The clock fault interrupts.

Reproduce
*********

.. driver-reproduce:: clock_control
