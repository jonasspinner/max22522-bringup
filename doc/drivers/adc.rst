.. _driver-adc:

ADC
###

The ADC measures voltages with 12 bit and a sign :cite:`adc-resolution`: single-ended at GPIO1_3 to GPIO1_6 and from
internal sources, or as difference between the pins ADP and ADN. The driver supports averaging in hardware, repeated
sampling and asynchronous reading.

.. driver-example:: test_adc.test_sine

   The Nucleo generates a sine with 20 Hz at ADN, and the driver samples it every millisecond. The readings contain
   :value:`test_adc.test_sine frequency .2f` and differ by at most
   :value:`test_adc.test_sine largest_deviation .1f` from an ideal sine.

Zephyr driver ``drivers/adc/adc_max22522.c``, devicetree binding ``adi,max22522-adc``.

Exposed hardware capabilities
*****************************

.. claims::

   - Eight channels, which are configurations of the single converter, read in the order of their number.
     :case:`adc.test_sequence_order`
   - Single-ended readings with 12 bit from the internal sources :case:`adc.test_internal_sources` and from
     GPIO1_3 to GPIO1_6. :test:`test_adc.test_gpio_input`
   - Differential readings with 13 bit between ADP and ADN. They differ by at most
     :value:`test_adc.test_differential largest_error .1f` from the voltage that the Nucleo measures.
     :test:`test_adc.test_differential`
   - Averages of 1 to 32 samples in hardware. :case:`adc.test_oversampling`
   - An acquisition time, in µs or cycles, that extends every sample. :case:`adc.test_acquisition_time`
   - Asynchronous reading, repeated sampling with an interval, and callbacks. :case:`adc.test_async`
     :case:`adc.test_interval` :test:`test_adc.test_sine` :case:`adc.test_callback`

Hardware that the driver does not expose
****************************************

.. claims::

   - Conversions that start with an edge at a GPIO, which works in the hardware.
     :test:`test_registers_adc.test_trigger_edge`
   - Free running conversions and conversions that start with an IO-Link message. :cite:`adc-triggers`
   - The delay between the trigger and the start of a conversion. :cite:`adc-start-delay`

Hardware limitations
********************

.. claims::

   - The startup after a reset takes :value:`registers startup .0f` with the PLL and
     :value:`registers_raw startup .0f` with the raw oscillator. :case:`registers.test_0_adc_startup`
     :case:`registers_raw.test_0_adc_startup`
   - A sample takes at least :value:`registers sample_time_with_delay_0 .0f` of HCLK. Longer times are
     ``ADC_AVG_DLY`` + 26 cycles. :case:`registers.test_adc_sample_time` :cite:`adc-conversion-time`
   - The input needs time to settle after a change of the source. Without a delay, the first reading of the
     internal reference is :value:`test_adc.test_settling buffered_without_delay .0f` instead of
     :value:`test_adc.test_settling buffered_settled .0f`. The driver therefore waits 10 µs by default.
     :test:`test_adc.test_settling`
   - The only internal reference has 1.25 V. Other references and gains return an error.
     :case:`adc.test_unsupported_setup` :case:`adc_err.test_adc_setup_invalid_reference`
   - Above the range, the value stays at :value:`test_registers_adc.test_range maximum .0f`
     (:value:`test_registers_adc.test_range maximum_voltage .0f`) and the clip bit is set.
     :test:`test_registers_adc.test_range`
   - A single reading of the internal reference has a noise of
     :value:`test_adc.test_noise noise_1_samples .2f` RMS, and the average of 32 samples
     :value:`test_adc.test_noise noise_32_samples .2f`. :test:`test_adc.test_noise`

Test setup
**********

The tests on the chip need no wires: they read the internal reference, ground and the temperature sensor.
For the other tests, the Nucleo applies a voltage to ADN and measures it with its own ADC, the DAC of the
MAX22522 drives ADP, and the pull resistors and the Nucleo drive GPIO1_3 to GPIO1_6. See
:ref:`hardware-tests` for the wiring.

.. wiring-figure:: SOURCE_ADN DAC_ADP DAC_R3 GPIO1_3 GPIO1_4 GPIO1_5 GPIO1_6 GND_1

Tests
*****

.. driver-tests:: adc
   :only: adc.* adc_raw.* adc_api.* adc_err.* registers.test_0_adc* registers.test_adc* registers_raw.test_0_adc* registers_raw.test_adc*

Not tested:

- The absolute accuracy against a calibrated instrument. The Nucleo is the only reference.

Reproduce
*********

.. driver-reproduce:: adc
   :only: adc.* adc_raw.* adc_api.* adc_err.* registers.test_0_adc* registers.test_adc* registers_raw.test_0_adc* registers_raw.test_adc*
