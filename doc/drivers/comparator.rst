.. _driver-comparator:

Comparator
##########

Zephyr driver ``drivers/comparator/comparator_max22522.c``, devicetree binding ``adi,max22522-comparator``.

Tests
*****

.. driver-tests:: comparator

Not tested:

- The input range, slow mode, filter and debouncing.
- Thresholds above :value:`test_comparator.test_threshold[shell_cmp] highest_threshold .0f`.

Test setup
**********

The DAC of the MAX22522 sets the threshold at CIN, and the voltage source of the Nucleo drives CIP. The
Nucleo records CMPO, the input, and a pin that the interrupt handler changes. The variable resistor R3 is a
load for the DAC, so that its voltage stays in the range of the other inputs at the same wire.

Exposed hardware capabilities
*****************************

.. claims::

   - The output, which is high if CIP is above CIN. Without hysteresis, it changes at most
     :value:`test_comparator.test_threshold[shell_cmp] largest_offset .1f` from the threshold.
     :test:`test_comparator.test_threshold` :case:`cmp_loopback.test_get_output`
   - Triggers for the rising edge, the falling edge, and both. :test:`test_comparator.test_interrupt`
     :case:`cmp_loopback.test_trigger_rising_edge_pending`
     :case:`cmp_loopback.test_trigger_falling_edge_pending`
     :case:`cmp_loopback.test_trigger_both_edges_pending`
   - The hysteresis, selected in the devicetree, measured with
     :value:`test_comparator.test_threshold[shell_cmp_hyst] hysteresis .1f`.
     :test:`test_comparator.test_threshold`
   - The input range, slow mode, filter and debouncing, selected in the devicetree. :cite:`cmp-slow-table`

Hardware that the driver does not expose
****************************************

.. claims::

   - Sending the output as process data of IO-Link, or directly to C/Q. :cite:`cmp-pdin-use`
   - Switching the variable resistor R3 with the output. It will need a driver for the resistors.
     :ref:`More about them <upstream>`. :cite:`cmp-pdin-table`

Hardware limitations
********************

.. claims::

   - The output is low while the comparator is disabled. Disabling it can therefore set the interrupt flag.
     :test:`test_registers_comparator.test_disabled_output`
   - The interrupt flag is also set while the interrupt is disabled.
     :test:`test_registers_comparator.test_flag_without_interrupt`

Reproduce
*********

.. driver-reproduce:: comparator
