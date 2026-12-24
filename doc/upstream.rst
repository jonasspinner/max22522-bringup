.. _upstream:

Zephyr pull requests
####################

Open pull requests of Zephyr that affect the MAX22522 port. The port does not depend on any of them.
State of 2026-12-24.

.. list-table::
   :header-rows: 1
   :widths: 15 40 45

   * - Pull request
     - Content
     - Effect on the port
   * - `99077 <https://github.com/zephyrproject-rtos/zephyr/pull/99077>`__
     - New driver class ``digipot``, with a driver for the AD5280 and AD5282. Changes were requested, and
       tests, documentation and an entry in ``MAINTAINERS.yml`` are missing.
     - Would fit the variable resistors R1 to R4, see below.
   * - `129876 <https://github.com/zephyrproject-rtos/zephyr/pull/129876>`__
     - Optional ``dac_read_value()``, which returns the current value of a DAC. The description mentions
       digital potentiometers as a use.
     - Simple to add to the DAC driver, whose register can be read. Suggests the DAC API as the
       alternative for the variable resistors.
   * - `123453 <https://github.com/zephyrproject-rtos/zephyr/pull/123453>`__ (draft)
     - ``west load``, which loads a program into RAM and starts it, also with J-Link. Not run on hardware
       yet.
     - Would replace ``west debug`` for programs that use RTT. It refuses programs with ``CONFIG_XIP=y``,
       which ``dts/overlays/ram_split.overlay`` needs. It disconnects the debugger, so
       semihosting does not work with it.

Variable resistors
******************

There is no driver for R1 to R4, because Zephyr has no API for them yet. The API of pull request 99077 sets, reads
and resets the position of a wiper. Open points for the MAX22522:

- **Reset:** the API requires a function that moves the wiper to the middle. The MAX22522 has no such
  command, so the driver would have to write the middle position.
- **Disconnecting:** R1, R2 and R4 have an enable bit, and R3 is open at position 0. The API has no function for
  this.
- **Number of positions:** R3 has 64 positions, the others have 256. An application cannot query this.
- **Control by the comparator:** CMPO can switch R3 on and off. This would be a devicetree property.
