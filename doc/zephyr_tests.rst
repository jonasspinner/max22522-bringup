.. _zephyr-tests:

Tests of Zephyr
###############

Zephyr has thousands of tests in its directory ``tests``. This page shows which of them apply to the MAX22522EVKIT, and
their results on the board. The tests of this repository are in :ref:`driver-validation`.

- **Board hardware:** tests of the drivers, which need the hardware of the board. All that apply were run, except the
  ones in :ref:`zephyr-tests-open`.
- **CPU and kernel:** tests of interrupts, the system timer and the scheduler. They depend on the port of the chip.
- **Software only:** tests that run on the board, but give the same information on any other one.
- **Other hardware:** tests for hardware that the board does not have.

The numbers come from the stored results. A program is one configuration of a test and contains several cases. Skipped
cases need something that the driver or the hardware does not have.

Board hardware
**************

.. zephyr-board-tests::

   adc drivers/adc/adc_api Single and repeated readings, asynchronous readings
   adc drivers/adc/adc_error_cases Rejects invalid settings
   comparator drivers/comparator/gpio_loopback Output and trigger, with an input signal from the Nucleo
   counter drivers/counter/counter_basic_api Start, stop, top value and alarms
   dac drivers/dac/dac_api Setup and writing values
   gpio drivers/gpio/gpio_api_1pin Output, input and polarity of the pin of the blue LED
   hwinfo drivers/hwinfo/api Device ID and cause of the last reset
   led drivers/led/led_api Turning on and off, brightness and blinking
   pwm drivers/pwm/pwm_api Setting the period and the pulse
   spi drivers/spi/spi_loopback Transfers, with the Nucleo as connection from MOSI to MISO
   watchdog drivers/watchdog/wdt_basic_api Reset after the timeout
   watchdog drivers/watchdog/wdt_error_cases Rejects invalid settings

``run.py`` starts the tests that need the Nucleo or a certain order, see :ref:`hardware-tests`. For example,
``hwinfo/api`` only passes directly after a reset by the watchdog, so it fails with Twister.

``gpio_api_1pin`` skips its interrupt cases, because pin 0 of a bank has no interrupt while it is an output. The tests
of this repository check the interrupts. ``gpio_get_direction`` also runs, but skips all cases, because the driver
does not have this optional function.

.. _zephyr-tests-open:

By hand or not run
==================

.. list-table::
   :header-rows: 1
   :widths: 26 18 56

   * - Test in ``tests/drivers``
     - Result
     - Reason
   * - ``gpio/gpio_basic_api``
     - passed by hand
     - Needs a wire in place of two wires to the Nucleo. :observed:`gpio-basic-api`
   * - ``eeprom/api``
     - passed by hand for the I2C EEPROM
     - Overwrites a few bytes of the I2C EEPROM. The overlay of the board disables the SPI EEPROM with the factory
       firmware, because the test writes to all enabled EEPROMs. :observed:`eeprom-api`
   * - ``i2c/i2c_at24``
     - not run
     - Would run with the I2C EEPROM, but overwrites its start. The tests of this repository check the same transfers in
       its last pages, see :doc:`drivers/i2c`.
   * - ``dac/dac_loopback``
     - not run
     - Not safe: it sets the DAC to 2.5 V, but the inputs of the ADC tolerate 1.8 V. It also needs the same reference
       voltage for both. See :doc:`drivers/dac` for a test with the ADC.
   * - ``pwm/pwm_loopback``
     - not possible
     - The driver cannot measure signals.
   * - ``i2c/i2c_api``, ``i2c/i2c_bme688``, ``i2c/i2c_ram``, ``spi/spi_ram``
     - not possible
     - Need a sensor or a memory chip that is not on the board.
   * - ``sensor/temp_sensor``
     - not selected
     - Looks for a devicetree node with the label ``temp_sensor``. See :doc:`drivers/sensor` for the tests of the
       temperature sensor.
   * - ``eeprom/shell``, ``sensor/shell``
     - not possible
     - Too large for the RAM of the chip.

There are no general tests for the drivers of the clock and the pins. Zephyr only has tests for the ones of other chips.

CPU and kernel
**************

.. zephyr-tests::

   arch/arm Interrupts, exceptions and context switches of Arm Cortex-M
   arch/common Interrupts and memory sections
   kernel/timer Timers
   kernel/sys_timer Monotonic system clock
   kernel/timeout Queues of timeouts
   kernel/tickless Idle without a periodic interrupt
   kernel/sleep Duration of sleeps
   kernel/early_sleep Sleeps during the start
   kernel/context Interrupt locks, idle and busy waiting
   kernel/sched Priorities, deadlines and preemption
   kernel/threads Threads and their stacks
   kernel/usage CPU time of threads
   kernel/fatal Fatal errors and stack overflows
   kernel/mem_protect Protection of the stack without an MPU
   kernel/device Initialization of devices
   kernel/workq Work queues
   kernel/mutex Mutexes
   kernel/semaphore Semaphores
   kernel/pipe Pipes

The other directories of ``tests/kernel`` with results are ``condvar``, ``events``, ``fifo``, ``lifo``, ``mbox``,
``mem_heap``, ``mem_slab``, ``msgq``, ``obj_core``, ``obj_tracking``, ``pending``, ``profiling``, ``queue``,
``spinlock`` and ``stack``.

.. zephyr-tests::

   kernel All directories of ``tests/kernel``

Some programs need more than the default 16 kB of RAM for data. The ones for pipes and work queues were run with
``dts/overlays/ram_24k_data.overlay``, and ``kernel/context`` with ``ram_32k_data.overlay``. ``kernel/poll``,
``kernel/mutex/mutex_api``, ``kernel/obj_core/obj_core`` and ``kernel/workq/work`` need more than 64 kB in total.

Twister does not select ``kernel/common``, ``kernel/sched/schedule_api``, ``kernel/timeout_pending``,
``kernel/threads/dynamic_thread_stack``, ``kernel/lifo/lifo_usage`` and ``kernel/msgq/msgq_usage``, because they ask for
more RAM than the board has by default. They were not run.

Software only
*************

Tests in ``tests/drivers`` that do not use the hardware:

.. zephyr-tests::

   drivers/audio/dmic_util Helper functions for microphones
   drivers/coredump/coredump_api Driver for memory dumps
   drivers/counter/counter_conversions Conversion between ticks and time
   drivers/gnss Parsing of messages from satellite receivers
   drivers/i2c/regset_target_lib Registers of an emulated I2C target
   drivers/ipm Messages with a simulated mailbox
   drivers/modem Parsing of messages from modems
   drivers/pulse_io Emulated pulse controller
   drivers/smbus/smbus_pec Checksums
   drivers/spi/dt_spec Macros for the devicetree

``can/shell`` and ``sensor/generic`` are too large for the default layout of the RAM.

Tests outside of ``tests/drivers``:

.. zephyr-tests::

   lib/c_lib C library
   lib/cbprintf_fp Formatted output with floating-point numbers
   lib/printk Formatted output of the kernel
   lib/sprintf Formatted output to strings
   lib/cpp C++
   lib All directories of ``tests/lib``
   subsys/logging Logging
   subsys/zbus Message bus
   subsys/debug Core dumps and other help for debugging
   subsys/input Input events
   subsys All directories of ``tests/subsys``
   net Networking without an interface
   ztest Test framework
   misc Sections with iterable objects
   integration Basic test of the kernel
   cmake Build system
   kconfig Configuration
   application_development Generated include files

The failed programs of ``lib/sprintf`` expect that ``CONFIG_STDOUT_CONSOLE=n`` turns off the output of the C library.
The RTT console of Zephyr ignores this option, unlike the UART console. This does not depend on the board.

The programs that were not built need modules that ``west.yml`` leaves out, such as Mbed TLS, zcbor and FatFs. For the
same reason, no program of ``tests/crypto`` was run. ``tests/benchmarks`` measures the speed of the kernel and was not
run. The other directories of ``tests`` have nothing for this board.

Other hardware
**************

.. zephyr-missing::

   The chip has no such interface: can console espi ethernet i2s i3c lin mipi_dbi mipi_dsi mspi pcie psi5 ptp_clock sdhc sent smbus uart udc usb w1 wifi
   The chip has no such unit: bbram clock_monitor crc dma edac entropy flash flash_api mbox memc mm mux opamp otp retained_mem rtc
   Not on the board: biometrics charger disk display fuel_gauge input lora mfd relay stepper
   Only for the drivers of other chips: clock_control firmware interrupt_controller pinctrl power regulator reset syscon tee timer tisci wuc
   See :ref:`zephyr-tests-open`: eeprom sensor
   Only for emulators and simulators: console_switching flash_simulator virtio virtualization

An I2C display can be connected to J10. ``tests/drivers/display`` does not select it, see :ref:`max22522evkit` for a
sample.

Twister also skips tests that ask for a protected user mode, several cores or a floating-point unit, which the
Cortex-M0 of the chip does not have. ``tests/drivers/build_all`` only builds drivers and does not run them.

Reproduce
*********

`Twister <https://docs.zephyrproject.org/latest/develop/test/twister.html>`__, the test runner of
Zephyr, expects a serial console. ``twister_console.py`` loads the programs with the J-Link and passes on the output
over RTT. Close other programs that use the J-Link first.
This run takes about 1.5 hours, and the software-only tests take the same time again.

.. code-block:: console

   source .venv/bin/activate
   CONSOLE=$PWD/max22522-bringup/tests/hardware/twister_console.py
   cd zephyr
   west twister -p max22522evkit --device-testing --device-serial-pty $CONSOLE --flash-command $CONSOLE \
     -x=CONFIG_RTT_TX_RETRY_CNT=50 --report-filtered -j 3 -M pass -O ../build/twister_board \
     -T tests/drivers -T tests/arch -T tests/kernel

For the software-only tests, use another output directory and ``-T`` with ``tests/lib``, ``tests/subsys``,
``tests/net``, ``tests/ztest``, ``tests/misc``, ``tests/integration``, ``tests/cmake``, ``tests/kconfig``,
``tests/application_development`` and ``tests/crypto``.

``hwinfo/api`` fails in this run, see above. For the programs with more RAM for data, use the same command with another
output directory, their directories after ``-T``, and the overlay:

.. code-block:: console

     -x=EXTRA_DTC_OVERLAY_FILE=$PWD/../max22522-bringup/dts/overlays/ram_24k_data.overlay

Three programs do not work with the default settings of the RTT console. Two tests of the logging stop or fail because
of the RTT backend of the logging, and the end of a core dump can get lost. They pass with other settings:

.. code-block:: console

     -x=CONFIG_LOG_BACKEND_RTT=n -x=CONFIG_RTT_TX_RETRY_IN_INTERRUPT=y

Only use them for these programs. ``logging.sync`` fails with them, and passes with the default settings.

The fixture ``-X eeprom`` adds ``eeprom/api``, which overwrites a few bytes of the I2C EEPROM.

``export_twister.py`` in ``tests/hardware`` copies the results of the runs to ``evidence/twister.json``. Several output
directories can be given:

.. code-block:: console

   python ../max22522-bringup/tests/hardware/export_twister.py ../build/twister_board

.. zephyr-version::
