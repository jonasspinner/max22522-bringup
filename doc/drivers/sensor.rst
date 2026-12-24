.. _driver-sensor:

Temperature sensor
##################

Zephyr driver ``drivers/sensor/adi/max22522_temp/max22522_temp.c``, devicetree binding ``adi,max22522-temp``. It
reads channel 7 of the :ref:`ADC <driver-adc>`.

Tests
*****

.. driver-tests:: sensor

Not tested:

- The accuracy, and temperatures other than the one of the room.

Test setup
**********

The tests run on the chip without wires. The temperature was not compared with a thermometer.

Exposed hardware capabilities
*****************************

.. claims::

   - The temperature of the die, :value:`die_temp temperature .1f 0.001 °C` during the test.
     :case:`die_temp.test_plausible`
   - Use of the ADC by the application at the same time. :case:`die_temp.test_shared_adc`

Hardware limitations
********************

.. claims::

   - The sensor is only as accurate as its voltage: 565 mV to 620 mV at 25 °C, and ±13 °C in total.
     :cite:`adc-ptat-25` :cite:`adc-ptat-precision`
   - It has to be enabled in the ADC. Otherwise the input shows
     :value:`test_registers_adc.test_temperature_enable disabled .0f` instead of
     :value:`test_registers_adc.test_temperature_enable enabled .0f`.
     :test:`test_registers_adc.test_temperature_enable`

Reproduce
*********

.. driver-reproduce:: sensor
