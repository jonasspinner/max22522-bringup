.. _max22522evkit:

MAX22522EVKIT
#############

The MAX22522EVKIT is the evaluation board for the :ref:`max22522`. It gives access
to all peripherals on headers and has an I2C and an SPI EEPROM to boot from.

.. figure:: img/max22522evkit.webp
   :alt: MAX22522EVKIT from above
   :align: center

   MAX22522EVKIT (image courtesy of Analog Devices, Inc., taken from the `MAX22522EVKIT web page
   <https://www.analog.com/en/resources/evaluation-hardware-and-software/evaluation-boards-kits/max22522evkit.html>`__)

Values are taken from the :ref:`user guide <max22522evkit-documents>`.

Overview
********

.. list-table::
   :widths: 30 70

   * - Supply
     - 5 V from USB at J16, which is enough for everything except IO-Link. With 24 V, 500 mA at TP2 (V24) and TP1
       (GND), or an IO-Link master at J13, IO-Link works as well.
   * - IO-Link
     - 4-pin M12 connector J13
   * - Debug
     - SWD on J1, 10 pins, 1.27 mm pitch. The reset pin is not connected.
   * - SPI EEPROM
     - U3, CAV25M01, 128 kB, connected by default
   * - I2C EEPROM
     - U2, M24128, 16 kB, not connected by default
   * - LEDs
     - RGB LED D1, power LED DS1 (green)
   * - USB
     - J16, only for the supply, without data

LEDs
****

The RGB LED D1 has a common anode at VL1, so its colors are on when the pin is low.

.. list-table::
   :header-rows: 1

   * - Color
     - Pin
     - Note
   * - Blue
     - GPIO2_0
     - via R9. For GPIO1_0, remove R9 and place R8.
   * - Red
     - LED2
     - Controlled by the IO-Link peripheral
   * - Green
     - LED1
     - Controlled by the IO-Link peripheral

Headers
*******

The picture shows the board from above with the default settings of the jumpers and switches. The pins are named as
printed on the board: GP10 is GPIO1_0. A white square is pin 1.

.. board-figure::

.. list-table::
   :header-rows: 1

   * - Header
     - Signals
   * - J1
     - SWD
   * - J2
     - Variable resistors
   * - J3
     - Comparator and DAC
   * - J4
     - Bank 1 GPIOs
   * - J5
     - Bank 2 GPIOs
   * - J8
     - ADC inputs ADP and ADN
   * - J10
     - I2C display (GPIO1_1, GPIO1_2)
   * - J17
     - I2C debug interface, Pmod
   * - J25
     - SPI EEPROM, Pmod pinout

.. list-table:: Pins of the analog headers
   :header-rows: 1

   * - Header
     - Pins
   * - J2
     - 1: V5A, 2: R1A, 3: R1W, 4: R1B, 5: R2A, 6: R2W, 7: R2B, 8: R3A, 9: R4A, 10: GND
   * - J3
     - 1: V5A, 2: CIP, 3: CIN, 4: GND, 5: CMPO, 6: DAC_OUT, 7: GND
   * - J8
     - 1: ADP, 2: ADN

Display
*******

An I2C OLED with 128x64 pixels fits on J10, whose pins are 1: GND, 2: VL1, 3: SCL and 4: SDA. Compare them with the
labels of the display, because some displays have GND and the supply the other way around. J6 has to be at 1-2, so that
VL1 has 3.3 V.

``samples/display`` shows a frame, text and a counter. The display driver of Zephyr writes up to 133 bytes at once, but
the :ref:`I2C controller <driver-i2c>` only supports 32 with the address. The patch in ``zephyr/patches`` adds an
option for shorter writes:

.. code-block:: console

   west patch -sm max22522-bringup apply
   west build -b max22522evkit max22522-bringup/samples/display
   west flash
   west patch -sm max22522-bringup reverse

The sample is for the SSD1306. If the image is shifted by two pixels, the display probably has an SH1106: add
``-- -DEXTRA_DTC_OVERLAY_FILE=sh1106.overlay`` to ``west build``. The overlay of the sample describes how to turn the
image.

``samples/live_values`` is built in the same way, and shows several drivers at once:

- top: the temperature of the die, and the output of the comparator (``CMP``)
- middle: the voltage at ADP over the last 13 s, from 0 V to 1.25 V, with a line above it while the comparator is high
- bottom: the current voltage at ADP

It needs the analog wires of the :ref:`hardware tests <hardware-tests>`. The DAC generates a triangle for ADP and for
the threshold of the comparator. The Nucleo sets the other input of the comparator, for example with
``la voltage 600`` in its shell. Without it, the input is open and the output of the comparator is random. The green
LED is on while the comparator is high, the red one while it is low.

The display can stay connected during the :ref:`hardware tests <hardware-tests>`. It only shifts the edges of SCL by a
few nanoseconds. :observed:`i2c-display-timing` The export of the evidence refuses results that were made with an
applied patch.

Jumpers and switches
********************

The picture above shows where to find them, with the default settings in orange.

.. list-table::
   :header-rows: 1

   * - Jumper
     - Default
     - Function
   * - J6
     - 1-2
     - VL1: 3.3 V (1-2) or 5 V (2-3)
   * - J7
     - 2-3
     - VL2: 1.8 V (1-2) or 3.3 V (2-3)
   * - J9
     - see below
     - Closed: holds the MAX22522 in reset
   * - J14
     - 1-2
     - V5LIN: PV24 (1-2) or V5 (2-3)
   * - J15
     - 1-2
     - V18LIN: V33 (1-2) or V18 (2-3)
   * - J19
     - closed
     - Connects V5A to V5
   * - J20
     - open
     - Connects the I2C EEPROM
   * - J25
     - closed
     - Connects the SPI EEPROM
   * - SW1
     - left
     - Debug interface: SWD (left) or I2C (right)
   * - SW3
     - 1 on, 2 to 4 off
     - 5 V supply: internal regulator (1 on), with external transistor (2 to 4 on)
       or external supply (all off)

The SPI EEPROM needs VL2 at 2.5 V or more.

The defaults are for a supply with 24 V. To run from USB at J16, or from 5 V at TP10, set J14 to 2-3 and all switches
of SW3 to off. The :ref:`hardware tests <hardware-tests>` show these settings.

Programming
***********

SWD
===

Connect a debugger to J1 and set SW1 to SWD. ``west flash`` loads a program to RAM and starts it. It keeps
running without the debugger, and is lost on a power cycle. Then, the board boots the firmware in the EEPROM.

All commands were tried with a J-Link as debug probe. ``jlink`` is the default, select another runner with
``-r``:

.. list-table::
   :header-rows: 1

   * - Runner
     - ``west flash``
     - ``west rtt``
     - ``west debug``
     - ``west reset``
   * - ``jlink``
     - yes
     - yes
     - yes
     - yes
   * - ``openocd``
     - yes
     - yes, restarts the program
     - yes
     - not supported by the runner
   * - ``pyocd``
     - yes
     - yes
     - enter ``monitor reset halt`` and ``load`` first
     - yes
   * - ``probe-rs``
     - yes
     - yes
     - after ``west flash``, does not load the program
     - not supported by the runner

``jlink`` needs a J-Link. The other runners should also work with other debug probes, which was not tested. ``openocd``
uses a J-Link unless the environment variable ``OPENOCD_INTERFACE`` names another interface configuration:

.. code-block:: console

   OPENOCD_INTERFACE=cmsis-dap west flash -r openocd

For an ST-LINK, use ``stlink-dap``.

The Nucleo also has a debugger. If it is connected, select the J-Link with ``-i`` and its serial number for
``pyocd``, or ``-i 1366:1020:`` and the number from ``probe-rs list`` for ``probe-rs``.

SPI EEPROM
==========

The board boots from the SPI EEPROM, which comes with a basic IO-Link example. To
write it, the user guide uses the USB2PMB2 adapter with the MAX22522 EEPROM tool for
Windows:

#. Remove the shunts from J25 and connect the adapter there.
#. In the tool, select little endian and 128 kB (24-bit address).
#. Read the .hex file, for a Zephyr program ``build/zephyr/zephyr.hex``, and write it to the EEPROM.
#. Read the EEPROM and compare it with the file.
#. Disconnect the adapter, put the shunts back and cycle the power.

This replaces the example, and was not tried with a Zephyr program. There is no ``west`` runner for the
EEPROM.

Without the shunts, the MAX22522 stayed in reset after power-up, and a debugger could not halt it.

.. list-table:: J25, EEPROM side
   :header-rows: 1

   * - Pin
     - EEPROM signal
     - MAX22522 pin on the opposite side
   * - 1
     - VCC
     - VL2 (2)
   * - 3
     - GND
     - GND (4)
   * - 5
     - SCLK
     - GPIO2_2 (6)
   * - 7
     - MISO
     - GPIO2_3 (8)
   * - 9
     - MOSI
     - GPIO2_4 (10)
   * - 11
     - CS
     - GPIO2_1 (12)

Contradictions in the user guide
********************************

To be checked on hardware:

- **J9:** The jumper table marks *closed* as the default, which holds the MAX22522 in
  reset. The text says that RESET/POK is pulled up by default. The photos on the product page show it open.
- **I2C EEPROM jumper:** The text names J21 and J22. In the schematic, it is J20, and
  J21 is an unpopulated write protect header. The schematic is used above.
- **LED color:** The text says that GPIO2_0 drives the red LED. In the schematic, it
  is the blue one, which also matches the quick start.

.. _max22522evkit-documents:

Documents
*********

``ref/download.sh`` downloads the PDF file to ``ref/max22522evkit/``, ``ref/pdf2md.py`` converts it to
Markdown.

- `Product page <https://www.analog.com/en/resources/evaluation-hardware-and-software/evaluation-boards-kits/max22522evkit.html>`__
- `MAX22522EVKIT user guide <https://www.analog.com/media/en/technical-documentation/user-guides/max22522evkit.pdf>`__,
  Rev. 0, 11/25, with schematics, layout and bill of materials
