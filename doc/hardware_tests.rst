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

Reports
*******

Every run writes a report to ``test-results/<date and time>/index.html``, and
``test-results/index.html`` lists all runs. A report contains the results, the commands sent to the
boards, plots of the recorded signals, and the versions of both repositories. Next to it are:

- a VCD file of every recording, for GTKWave or PulseView
- ``results.json`` with the results
- a patch with the changes that were not committed, without the content of new files

Describe the setup or the purpose of a run with ``--note "..."``. The directory is not under version
control.

Results
*******

Measured on one MAX22522EVKIT:

- All pins of both banks work as input and output, and both interrupts work.
- ``tests/drivers/gpio/gpio_basic_api`` of Zephyr passes. It needs a wire from GPIO1_0 to GPIO1_3
  (J4 pins 2 and 5) in place of their wires to the Nucleo.
- A wait of 1 ms takes 0.986 ms, because the internal oscillator runs about 1.2 % faster than its
  nominal frequency.
- Edge interrupts work with up to 60 kHz at GPIO1_0. From 20 kHz, about 0.5 % to 0.8 % of the edges
  are missed, probably while other interrupts are handled.
