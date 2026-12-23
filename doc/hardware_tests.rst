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

Running the tests
*****************

.. code-block:: console

   cd max22522-bringup/tests/hardware
   pytest

``test_logic_analyzer.py`` checks the logic analyzer with its own signals. Disconnect port E
before running it, as it drives all pins. If more than one ST-LINK is connected, select the
serial port with ``--analyzer``.

Not checked yet:

- The counter at high frequencies, which needs a wire from PE9 to PE0.
- The clock of the Nucleo. All measured frequencies depend on it.
