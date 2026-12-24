.. _hardware-tests:

Hardware tests
##############

A Nucleo H563ZI is the measuring instrument for the :ref:`max22522evkit`. It runs
``apps/logic_analyzer`` and is controlled through the serial port of its ST-LINK. The tests in
``tests/hardware`` run on the host with pytest.

Logic analyzer
**************

The firmware uses port E of the Nucleo:

.. list-table::
   :widths: 30 70

   * - Pins
     - PE0 and PE2 to PE15, 3.3 V. PE1 is not available on this board.
   * - Capture
     - All pins at once, up to 60 MHz for 32000 samples and up to 20 MHz for 163840
       samples. Optionally starts at an edge of a pin.
   * - Pin control
     - Input with or without pull, push-pull output, open-drain output
   * - Counter
     - Rising edges on PE0
   * - Signal source
     - PWM on PE9
   * - Voltage source
     - 20 mV to 1800 mV on PA5, measured with the ADC of the Nucleo. ``la follow`` switches the
       voltage with a pin of port E.
   * - SPI target
     - PE2 (SCLK), PE5 (MISO), PE6 (MOSI), any other pin as chip select
   * - SPI loopback
     - Copies PE6 (MOSI) to PE5 (MISO) in software, up to about 2 MHz

Higher rates are rejected: at 80 MHz, and at 48 MHz for more than 32000 samples, samples got
lost.

Build and flash it, with only the Nucleo's ST-LINK connected or selected:

.. code-block:: console

   west build -b nucleo_h563zi max22522-bringup/apps/logic_analyzer
   west flash

The commands are also available in a terminal at 921600 baud, see ``la --help``.

Checking the logic analyzer
***************************

``test_logic_analyzer.py`` checks the logic analyzer with its own signals. It drives all pins of
port E, so disconnect them first:

.. code-block:: console

   cd max22522-bringup/tests/hardware
   pytest --disconnected

If more than one ST-LINK is connected, select the serial port with ``--analyzer``.

Not checked yet:

- The counter at high frequencies, which needs a wire from PE9 to PE0.
- The clock of the Nucleo. All measured frequencies depend on it.

Wiring
******

Remove the power of both boards before connecting them. Both have to use 3.3 V: set J6 of the
MAX22522EVKIT to 1-2 and J7 to 2-3.

.. list-table:: Bank 1, J4 of the MAX22522EVKIT
   :header-rows: 1

   * - J4
     - MAX22522
     - Nucleo
     - Position
   * - 2
     - GPIO1_0
     - PE9
     - CN10 pin 4 (D6)
   * - 3
     - GPIO1_1
     - PE11
     - CN10 pin 6 (D5)
   * - 4
     - GPIO1_2
     - PE13
     - CN10 pin 10 (D3)
   * - 5
     - GPIO1_3
     - PE0
     - CN10 pin 33 (D34)
   * - 6
     - GPIO1_4
     - PE14
     - CN10 pin 8 (D4)
   * - 7
     - GPIO1_5
     - PE8
     - CN10 pin 18 (D42)
   * - 8
     - GPIO1_6
     - PE7
     - CN10 pin 20 (D41)
   * - 9
     - GND
     - GND
     - CN10 pin 5

Pin 1 of J4 and J5 is a supply and stays open.

Bank 2 is shared with the SPI EEPROM. Leave all shunts on J25: the MAX22522 stayed in reset when it
was powered up without the EEPROM. The GPIO tests only cause a few edges on these pins, too few for a
command to the EEPROM.

.. list-table:: Bank 2, J5 of the MAX22522EVKIT
   :header-rows: 1

   * - J5
     - MAX22522
     - Nucleo
     - Position
   * - 2
     - GPIO2_0
     - PE10
     - CN10 pin 24 (D40)
   * - 3
     - GPIO2_1
     - PE4
     - CN9 pin 16 (D57)
   * - 4
     - GPIO2_2
     - PE2
     - CN9 pin 14 (D56)
   * - 5
     - GPIO2_3
     - PE5
     - CN9 pin 18 (D58)
   * - 6
     - GPIO2_4
     - PE6
     - CN9 pin 20 (D59)
   * - 7
     - GND
     - GND
     - CN9 pin 12

The DAC, the differential inputs of the ADC and the comparator need more wires. DAC_OUT and PA5 are
needed several times, for example with a breadboard.

.. list-table:: Analog signals, J2, J3 and J8 of the MAX22522EVKIT
   :header-rows: 1

   * - From
     - To
     - Purpose
   * - J3 pin 6 (DAC_OUT)
     - J8 pin 1 (ADP)
     - Measures the output of the DAC
   * - J3 pin 6 (DAC_OUT)
     - J2 pin 8 (R3A)
     - Variable resistor R3 as load of the DAC
   * - Nucleo CN7 pin 10 (D13, PA5)
     - J8 pin 2 (ADN)
     - Voltage source
   * - J3 pin 6 (DAC_OUT)
     - J3 pin 3 (CIN)
     - Threshold of the comparator
   * - Nucleo CN7 pin 10 (D13, PA5)
     - J3 pin 2 (CIP)
     - Input of the comparator
   * - J3 pin 5 (CMPO), through 10 kOhm
     - Nucleo CN10 pin 30 (D37, PE15)
     - Output of the comparator. The resistor limits the current, because the output has 5 V.

.. warning::

   Pin 1 of J2 and J3 has 5 V. ADP and ADN tolerate at most 0.3 V more than V18 (1.8 V).

   The DAC can output up to 5 V, so with these wires, values above 20 need R3 as load. The tests in
   ``tests/hardware`` enable it before they start a program, and ``evkit dac`` refuses higher values
   without it. Other programs, for example started with ``west debug``, have no such protection.

Testing the MAX22522
********************

Without wires, ``tests/gpio`` checks the GPIO and pinctrl drivers. It uses the pull resistors to
generate input signals.

With the wires, the tests control the MAX22522 through ``apps/evkit_shell`` and a J-Link, whose
software has to be installed. Add ``--bank2`` if bank 2 is connected as well:

.. code-block:: console

   west build -b max22522evkit -d build/evkit_shell max22522-bringup/apps/evkit_shell
   cd max22522-bringup/tests/hardware
   pytest --evkit=../../../build/evkit_shell

Zephyr tests, including ``tests/gpio``, run with ``--ztest=<build directory>``. The option can be
repeated and combined with the others.

Build them with ``-- -DCONFIG_RTT_TX_RETRY_CNT=50``. By default, the console drops text if its buffer of
1 kB is full for more than 4 ms. ``dac_api`` lost the end of its output in about 5 % of the runs, and the
test then waits for it until its timeout.

I2C
===

The I2C tests use the M24128 EEPROM of the MAX22522EVKIT. Place all shunts of J20 and remove the
display. There are three drivers to compare:

.. list-table::
   :header-rows: 1

   * - Driver
     - Location
     - Overlay in ``dts/overlays``
   * - Hardware only, returns ``-ENOTSUP`` for transfers that the controller does not support
     - Zephyr, ``i2c_max22522.c``
     - none
   * - Hybrid, uses software for these transfers
     - this repository, ``i2c_max22522_hybrid.c``
     - ``i2c_hybrid.overlay``
   * - Software only, for comparison
     - Zephyr, ``gpio-i2c``
     - ``i2c_gpio.overlay``

``tests/i2c`` checks the drivers on the chip. It writes to the last two pages of the EEPROM and erases
them afterwards. ``test_i2c.py`` checks the signals and uses ``apps/evkit_shell`` with ``i2c.conf``.
Select a driver with its overlay:

.. code-block:: console

   OVERLAY=$PWD/max22522-bringup/dts/overlays/i2c_hybrid.overlay
   west build -b max22522evkit -d build/i2c_hybrid max22522-bringup/tests/i2c -- \
     -DEXTRA_DTC_OVERLAY_FILE=$OVERLAY
   west build -b max22522evkit -d build/shell_hybrid max22522-bringup/apps/evkit_shell -- \
     -DEXTRA_CONF_FILE=i2c.conf -DEXTRA_DTC_OVERLAY_FILE=$OVERLAY
   cd max22522-bringup/tests/hardware
   pytest --ztest=../../../build/i2c_hybrid --i2c=../../../build/shell_hybrid

``--ztest`` and ``--i2c`` can be repeated to test several drivers in one run.

``tests/drivers/eeprom/api`` of Zephyr works as well. It overwrites a few bytes at the start and at a quarter
of the EEPROM and does not erase them. The hybrid driver also needs ``-DCONFIG_GPIO=y`` there.

Clock
=====

``tests/clock`` runs on the chip without wires. It checks the state of the PLL, the reported rate, and
that the driver recovers from the configuration of a previous application and from a failed commit.
``test_busy_wait`` in ``test_gpio.py`` measures the frequency with the Nucleo.

The board uses the PLL. Overlays in ``dts/overlays`` select the other configurations for any
application:

.. code-block:: console

   DIR=$PWD/max22522-bringup
   west build -b max22522evkit -d build/clock_raw $DIR/tests/clock -- \
     -DEXTRA_DTC_OVERLAY_FILE=$DIR/dts/overlays/clock_raw.overlay
   west build -b max22522evkit -d build/clock_div2 $DIR/tests/clock -- \
     -DEXTRA_DTC_OVERLAY_FILE=$DIR/dts/overlays/clock_pll_div2.overlay

PWM
===

``test_pwm.py`` measures the period and the pulse of the output at GPIO1_3, for both polarities, 0 % and
100 %, and changes while the timer is running. It uses ``apps/evkit_shell`` with ``pwm.conf``.
``tests/drivers/pwm/pwm_api`` of Zephyr runs on the chip, but does not check the signal.

.. code-block:: console

   DIR=$PWD/max22522-bringup
   west build -b max22522evkit -d build/shell_pwm $DIR/apps/evkit_shell -- -DEXTRA_CONF_FILE=pwm.conf
   west build -b max22522evkit -d build/pwm_api zephyr/tests/drivers/pwm/pwm_api
   cd $DIR/tests/hardware
   pytest test_pwm.py test_ztest.py --pwm=../../../build/shell_pwm --ztest=../../../build/pwm_api

ADC and DAC
===========

.. list-table::
   :header-rows: 1

   * - Test
     - Purpose
   * - ``tests/adc``, ``tests/dac``
     - Run on the chip without wires: internal sources of the ADC, register of the DAC, errors
   * - ``test_adc.py``
     - Settling, noise and the inputs GPIO1_3 to GPIO1_6. With ``--analog`` also differential readings
       against the voltage source of the Nucleo.
   * - ``test_dac.py``
     - Linearity without load for values up to 20, and all values with R3 as load. Needs ``--analog``.
   * - ``tests/drivers/adc/adc_api``, ``tests/drivers/adc/adc_error_cases`` and
       ``tests/drivers/dac/dac_api`` of Zephyr
     - Run on the chip and do not check the voltage

The hardware tests use ``apps/evkit_shell`` with ``adc.conf``. ``--analog`` states that the wires for
the analog signals are connected:

.. code-block:: console

   DIR=$PWD/max22522-bringup
   west build -b max22522evkit -d build/shell_adc $DIR/apps/evkit_shell -- -DEXTRA_CONF_FILE=adc.conf
   west build -b max22522evkit -d build/adc $DIR/tests/adc
   west build -b max22522evkit -d build/dac $DIR/tests/dac
   cd $DIR/tests/hardware
   pytest test_adc.py test_dac.py test_ztest.py --analog --adc=../../../build/shell_adc \
     --ztest=../../../build/adc --ztest=../../../build/dac

Comparator
==========

``test_comparator.py`` searches the input voltage at which the output changes, for several thresholds from
the DAC, and checks the interrupts. GPIO1_6 drives the input: the Nucleo copies its level to PA5 with
1.5 V. The handler shows the output at GPIO1_0. The tests use ``apps/evkit_shell`` with
``comparator.conf``, and ``dts/overlays/comparator_hysteresis.overlay`` enables the hysteresis.

``test_comparator_loopback.py`` runs ``tests/drivers/comparator/gpio_loopback`` of Zephyr in the same way,
without a wire from GPIO1_6 to CIP.

.. code-block:: console

   DIR=$PWD/max22522-bringup
   west build -b max22522evkit -d build/shell_cmp $DIR/apps/evkit_shell -- \
     -DEXTRA_CONF_FILE=comparator.conf
   west build -b max22522evkit -d build/shell_cmp_hyst $DIR/apps/evkit_shell -- \
     -DEXTRA_CONF_FILE=comparator.conf \
     -DEXTRA_DTC_OVERLAY_FILE=$DIR/dts/overlays/comparator_hysteresis.overlay
   west build -b max22522evkit -d build/cmp_loopback \
     zephyr/tests/drivers/comparator/gpio_loopback -- -DCONFIG_RTT_TX_RETRY_CNT=50
   cd $DIR/tests/hardware
   pytest test_comparator.py test_comparator_loopback.py --analog \
     --comparator=../../../build/shell_cmp --comparator=../../../build/shell_cmp_hyst \
     --comparator-loopback=../../../build/cmp_loopback

Watchdog
========

``test_watchdog.py`` measures the time from the start of the watchdog until the reset, with and without
feeding, and checks that feeding too early causes a reset. GPIO1_0 is high until the reset, and GPIO1_4
has a pulse before every feed. The tests use ``apps/evkit_shell`` with ``watchdog.conf``. The program has
to start again after the reset, which needs ``dts/overlays/ram_split.overlay``, see :ref:`max22522`.

The tests also check that the ``hwinfo`` driver reports the watchdog as cause of the reset.
``tests/drivers/hwinfo/api`` of Zephyr only passes if the last reset cause is still set, so run it directly after
``test_watchdog.py``.

``tests/drivers/watchdog/wdt_basic_api`` and ``tests/drivers/watchdog/wdt_error_cases`` of Zephyr run on
the chip. ``test_ztest.py`` needs the boot banner, which the first one disables.

.. code-block:: console

   DIR=$PWD/max22522-bringup
   west build -b max22522evkit -d build/shell_wdt $DIR/apps/evkit_shell -- \
     -DEXTRA_CONF_FILE=watchdog.conf -DCONFIG_XIP=y \
     -DEXTRA_DTC_OVERLAY_FILE=$DIR/dts/overlays/ram_split.overlay
   west build -b max22522evkit -d build/wdt_api zephyr/tests/drivers/watchdog/wdt_basic_api -- \
     -DCONFIG_BOOT_BANNER=y -DCONFIG_RTT_TX_RETRY_CNT=50
   west build -b max22522evkit -d build/wdt_err zephyr/tests/drivers/watchdog/wdt_error_cases -- \
     -DCONFIG_RTT_TX_RETRY_CNT=50
   cd $DIR/tests/hardware
   pytest test_watchdog.py test_ztest.py --watchdog=../../../build/shell_wdt \
     --ztest=../../../build/wdt_api --ztest=../../../build/wdt_err

SPI
===

The SPI tests need the wires of bank 2, and the shunts on J25. They never send the write enable command
to the SPI EEPROM, so they cannot change the firmware in it. ``tests/spi`` also disables writing at the
beginning, and checks at the end that it is still disabled.

.. list-table::
   :header-rows: 1

   * - Test
     - Purpose
   * - ``tests/spi``
     - Runs on the chip and reads from the SPI EEPROM: lengths, speeds, modes 0 and 3, split buffers,
       held chip select, asynchronous transfers, errors
   * - ``test_spi.py``
     - Data in both directions in all modes with the Nucleo as target, signals of all lines, and chip
       select CS0 with the EEPROM. Uses ``apps/evkit_shell`` with ``spi.conf`` and ``spi.overlay``.
   * - ``test_spi_loopback.py``
     - ``tests/drivers/spi/spi_loopback`` of Zephyr. The Nucleo copies MOSI to MISO in software, so no
       wire has to be changed. This limits SCLK to about 2 MHz.

.. code-block:: console

   DIR=$PWD/max22522-bringup
   west build -b max22522evkit -d build/spi $DIR/tests/spi -- -DCONFIG_SPI_ASYNC=y
   west build -b max22522evkit -d build/shell_spi $DIR/apps/evkit_shell -- \
     -DEXTRA_CONF_FILE=spi.conf -DEXTRA_DTC_OVERLAY_FILE=spi.overlay
   west build -b max22522evkit -d build/spi_loopback zephyr/tests/drivers/spi/spi_loopback -- \
     -DEXTRA_DTC_OVERLAY_FILE=$DIR/dts/overlays/spi_loopback_nucleo.overlay
   cd $DIR/tests/hardware
   pytest --ztest=../../../build/spi --spi=../../../build/shell_spi \
     --loopback=../../../build/spi_loopback

``dts/overlays/spi_bitbang.overlay`` selects the ``spi-bitbang`` driver of Zephyr for ``tests/spi``, for
comparison. That driver ends a transfer too early if received data in the middle is skipped.

Counter, LEDs and temperature sensor
====================================

These tests run on the chip without wires:

.. list-table::
   :header-rows: 1

   * - Test
     - Purpose
   * - ``tests/counter``
     - Alarms at the first and last value, short and late alarms, changes of the top value
   * - ``tests/led``
     - Registers of LED1 and LED2. Whether the LEDs light up has to be checked by eye.
   * - ``tests/die_temp``
     - Plausible temperature, and use of the ADC by the application at the same time
   * - ``tests/drivers/counter/counter_basic_api`` and ``tests/drivers/led/led_api`` of Zephyr
     - General behavior of the drivers

.. code-block:: console

   DIR=$PWD/max22522-bringup
   west build -b max22522evkit -d build/counter $DIR/tests/counter
   west build -b max22522evkit -d build/led $DIR/tests/led
   west build -b max22522evkit -d build/die_temp $DIR/tests/die_temp
   cd $DIR/tests/hardware
   pytest test_ztest.py --ztest=../../../build/counter --ztest=../../../build/led \
     --ztest=../../../build/die_temp

Reports
*******

Every run writes a report to ``test-results/<date and time>/index.html``, and
``test-results/index.html`` lists all runs. A report contains the results, the commands sent to the
boards, plots of the recorded signals and measured values, and the versions of both repositories. Tags show the drivers
that are the focus of a test, not those it only uses. They come from the ``drivers`` marker in Python, or
from the ``tags`` in ``tests.yaml`` or ``testcase.yaml`` for tests that run on the chip. Next to the
report are:

- a VCD file of every recording, for GTKWave or PulseView
- a CSV file with the measured values of every chart
- ``results.json`` with the results
- a patch with the changes that were not committed, without the content of new files

Describe the setup or the purpose of a run with ``--note "..."``. The directory is not under version
control. Tests that were aborted are shown as interrupted.

Results
*******

Measured on one MAX22522EVKIT:

- All pins of both banks work as input and output, and both interrupts work.
- ``tests/drivers/gpio/gpio_basic_api`` of Zephyr passes. It needs a wire from GPIO1_0 to GPIO1_3
  (J4 pins 2 and 5) in place of their wires to the Nucleo.
- A wait of 1 ms takes 1.001 ms with the PLL, and 0.985 ms with the raw oscillator, which runs about
  1.2 % faster than its nominal frequency.
- With the raw oscillator, edge interrupts work with up to 60 kHz at GPIO1_0. From 20 kHz, about 0.5 % to 0.8 % of the edges
  are missed, probably while other interrupts are handled.
- Differential ADC readings differ by at most about 4 mV from the voltage that the Nucleo measures, from
  -1.2 V to 0.7 V. Below -1.25 V, the reading stays at the minimum.
- A single reading of the internal reference has a noise of about 1 LSB (0.3 mV) RMS.
- Without load, the DAC has 72.1 mV per step for the values 0 to 20, and deviates by about 0.01 steps
  from a straight line. This corresponds to a full scale of 4.61 V. V5A was not measured
  separately.
- With R3 as load, all values of the DAC were set. The curve is not linear, see :ref:`max22522`.
  Accuracy above value 20 is not checked.
- The comparator changes its output within about 15 mV of the threshold without hysteresis. With hysteresis,
  the voltages for a rising and a falling input are 27 mV apart on average. Thresholds up to 1.46 V
  were checked, not the range up to V5A.
- The interrupt handler of the comparator changes a pin 10 µs after the input.
- The alarm handler of the counter runs about 100 cycles (3 µs) after the alarm.
- LED1 (green) and LED2 (red) turn on and off and blink as set by the driver, checked by eye with periods of
  1008 ms and 252 ms.
- The temperature sensor showed 23 °C. This was not compared with a thermometer.
- The watchdog resets the chip about 1.1 % before the configured time, for timeouts from 100 ms to 2 s,
  because the raw oscillator runs faster than its nominal frequency.
