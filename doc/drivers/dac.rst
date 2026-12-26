.. _driver-dac:

DAC
###

The DAC has one output with 6 bit :cite:`dac-resolution` and the supply V5A as full scale :cite:`dac-full-scale`. The
output has no buffer, so its voltage depends on the load.

.. driver-example:: test_dac.test_all_values

   The output for all values, measured with the ADC of the MAX22522. With R3 as load, the voltage stays in the range of
   the ADC.

Zephyr driver ``drivers/dac/dac_max22522.c``, devicetree binding ``adi,max22522-dac``.

Exposed hardware capabilities
*****************************

.. claims::

   - One channel with 6 bit. All values reach the hardware. :case:`dac.test_write_value`
     :test:`test_dac.test_all_values`
   - Without load, a step has :value:`test_dac.test_linearity step .1f`, and the output deviates by at most
     :value:`test_dac.test_linearity largest_deviation .3f` from a straight line for the values 0 to 20.
     :test:`test_dac.test_linearity`
   - The output is off until the channel is set up. :case:`dac.test_0_disabled_after_boot`

Hardware limitations
********************

.. claims::

   - The full scale is the supply V5A, there is no reference. The measured steps correspond to
     :value:`test_dac.test_linearity full_scale .2f 0.001 V`. :test:`test_dac.test_linearity`
     :cite:`dac-full-scale`
   - The output has no buffer, so a load changes the voltage. With R3 as load, it is
     :value:`test_dac.test_all_values loaded_20 .0f` instead of
     :value:`test_dac.test_all_values unloaded_20 .0f` for the value 20.
     :test:`test_dac.test_all_values` :cite:`dac-resistance`
   - A buffered or an internal output returns an error. :case:`dac.test_unsupported_setup`

Test setup
**********

The ADC of the MAX22522 measures DACO1 through a wire to ADP, against the voltage source of the Nucleo at ADN.
The ADC tolerates 1.8 V, but the DAC can output up to 5 V. Values above 20 therefore need the variable resistor
R3 as load.

.. wiring-figure:: SOURCE_ADN DAC_ADP DAC_R3 GND_1

Tests
*****

.. driver-tests:: dac

Not tested:

- The linearity above value 20 without load.
- The absolute accuracy, because V5A was not measured.

Reproduce
*********

.. driver-reproduce:: dac
