.. _max22522-bringup:

MAX22522 bring-up
#################

This project brings the `Zephyr <https://zephyrproject.org>`__ real-time operating system to the MAX22522 from Analog
Devices. The chip combines an Arm Cortex-M0 with a transceiver for IO-Link, a standard that connects sensors and
actuators in industrial automation. With this project, applications for the chip can use Zephyr and its standard driver
APIs.

It consists of two repositories:

- a **branch of Zephyr** with the support for the chip, its drivers, and the evaluation board MAX22522EVKIT,
- **this repository** with samples, hardware tests and this documentation. It also downloads the branch of Zephyr.

What works
**********

There are drivers for GPIO, I2C, SPI, ADC, DAC, comparator, PWM, counter, watchdog, LEDs, the temperature sensor and the
clocks. They were tested on the board, with a second board that measures the signals. :ref:`driver-validation` shows the
results and the limits of each driver.

Not supported are IO-Link and the variable resistors. The port is not part of the official Zephyr repository.

Getting started
***************

For the first program, you need:

- a MAX22522EVKIT with a Micro-USB cable for its supply,
- a SEGGER J-Link with its software, and a cable for the 10-pin SWD connector,
- a computer that is set up for Zephyr. Its `Getting Started Guide
  <https://docs.zephyrproject.org/latest/develop/getting_started/index.html>`__ lists the packages to install. The
  following steps replace the rest of the guide.

The commands are for Linux.

1. Create a workspace:

   .. code-block:: console

      mkdir max22522-ws && cd max22522-ws
      git clone https://github.com/jonasspinner/max22522-bringup.git
      python3 -m venv .venv && source .venv/bin/activate
      pip install west
      west init -l max22522-bringup
      west update
      west packages pip --install
      cd zephyr && west sdk install -t arm-zephyr-eabi && cd ..

2. Connect the board: the J-Link to J1, and USB to J16 for the supply. Set SW1 to the left (SWD), J14 to 2-3 and all
   switches of SW3 to off, and leave the other jumpers at their defaults. J9 has to be open, a closed J9 holds the chip in
   reset. The :ref:`hardware tests <hardware-tests>` have a picture of these settings.

3. Build a program and load it to the RAM of the chip:

   .. code-block:: console

      west build -b max22522evkit max22522-bringup/samples/hello_world
      west flash

4. The chip has no UART, so the output goes through the debugger. Show it, and stop with Ctrl+C:

   .. code-block:: console

      west rtt

   It ends with ``Hello World! max22522evkit/max22522``.

The program is lost when the board loses power. In a new terminal, run ``source .venv/bin/activate`` in the workspace
first. To build another program, add ``-p`` to ``west build``. For example, ``samples/leds`` lets the LED of the board
light up and blink in green and red.

Where to go next
****************

- :ref:`max22522`: the chip, with its memory map, clocks and pins
- :ref:`max22522evkit`: the board, with its headers and jumpers, and how to connect a display
- :ref:`driver-validation`: what each driver can do, and how it was tested
- :ref:`zephyr-tests`: which tests of Zephyr apply to the board, and their results
- :ref:`hardware-tests`: how to set up and run the tests
- :ref:`evidence`: test results and quotes that support the statements about the drivers
- :ref:`upstream`: open pull requests of Zephyr that affect the port

.. Add new pages to this toctree to have them show up in the sidebar.

.. toctree::
   :maxdepth: 2
   :hidden:

   max22522
   max22522evkit
   hardware_tests
   drivers/index
   zephyr_tests
   evidence/index
   upstream
