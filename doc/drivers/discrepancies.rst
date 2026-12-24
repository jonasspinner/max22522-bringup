.. _discrepancies:

Notes on the documentation of the hardware
##########################################

Where the reference manual (RM) and the data sheet (DS) contradict themselves or each other, and where the hardware
does something else. The :ref:`citations <evidence-documents>` contain the quotes and the revisions.

Hardware differs from the documents
***********************************

Measured on one MAX22522EVKIT.

.. claims::

   .. list-table::
      :header-rows: 1
      :widths: 12 34 34 20

      * - Part
        - Document
        - Hardware
        - Evidence
      * - SPI
        - ``CS_POL`` = 0 is active low.
        - ``CS_POL`` = 1 is active low, and 0 is active high.
        - :cite:`spi-cs-pol` :test:`test_registers_spi.test_chip_select_polarity`
      * - I2C
        - The command ``0xD0`` reads the data in the example.
        - It writes all bytes of the FIFO and reads nothing. A read needs the bit ``I2C_READ`` instead of
          ``I2C_WRITE``.
        - :cite:`i2c-read-example` :test:`test_registers_i2c.test_read_command_of_manual`
          :test:`test_registers_i2c.test_read`
      * - I2C
        - ``I2C_RX_ACK_STATUS`` is set when an ACK is received.
        - It is 1 if the device did **not** acknowledge, as the decoding of the bit says.
        - :cite:`i2c-ack-set` :cite:`i2c-ack-decode` :test:`test_registers_i2c.test_nack_flag`
      * - I2C
        - A prescaler of 5 gives 1 MHz with 36 MHz.
        - It gives :value:`test_registers_i2c.test_scl_period measured_5 .0f`. The formula gives
          :value:`test_registers_i2c.test_scl_period calculated_5 .0f`, because every period is longer than
          calculated.
        - :cite:`i2c-prescaler-example` :cite:`i2c-prescaler-formula`
          :test:`test_registers_i2c.test_scl_period`
      * - ADC
        - The trigger mode 010 is the rising and 011 the falling edge.
        - 010 is the falling and 011 the rising edge, as in the register description.
        - :cite:`adc-trigger-text` :cite:`adc-trigger-map` :test:`test_registers_adc.test_trigger_edge`
      * - ADC
        - ``ADC_AVG_DLY`` is the time of a sample minus 7 cycles.
        - The time of a sample is ``ADC_AVG_DLY`` + 26 cycles, and at least 33 cycles.
        - :cite:`adc-delay-formula` :case:`registers.test_adc_sample_time`
      * - ADC
        - The temperature is (V − 590 mV) / (2 mV/°C).
        - The sensor has 590 mV at 25 °C, so 25 °C are missing. It had
          :value:`test_registers_adc.test_temperature_enable enabled .0f` at room temperature.
        - :cite:`adc-ptat-formula` :cite:`adc-ptat-25` :test:`test_registers_adc.test_temperature_enable`
      * - Timer
        - It is based on the 18 MHz raw oscillator.
        - It runs from HCLK, with every source and divider.
        - :cite:`timer-raw-clock` :test:`test_registers_timer.test_clock`
      * - Clock
        - The device uses the raw oscillator after a system reset.
        - The clock configuration survives a system reset. The driver has to replace the one of the previous program.
        - :cite:`clock-after-reset` :test:`test_registers_clock.test_system_reset`
          :case:`clock_pll.test_init_after_other_configuration`
      * - Clock
        - ``COMMIT`` is cleared automatically after the registers are updated.
        - It stays set after a failed change. The driver recovers by clearing ``CLK_CTRL_EN`` first.
        - :cite:`clock-commit-bit` :case:`clock_pll.test_init_after_failed_commit`
      * - Clock
        - ``RDIV`` = 0x1E divides by 16.
        - ``RDIV`` divides by its value plus 1. It was only tested with 19, which divides by 20 and gives
          :value:`test_registers_timer.test_clock[pll_raw] hclk .1f` from the raw oscillator with the PLL.
        - :cite:`clock-rdiv` :test:`test_registers_timer.test_clock`
      * - Watchdog
        - ``WDT_MAX`` and ``WDT_MIN`` are not locked while the watchdog is enabled.
        - ``WDT_MAX`` cannot be changed while the watchdog is enabled.
        - :cite:`wdt-not-locked` :test:`test_registers_watchdog.test_max_while_enabled`
      * - Watchdog
        - The watchdog resets the core when the timer reaches ``WDT_MIN``.
        - It resets the core if it is fed before ``WDT_MIN``, as the description of the watchdog says.
        - :cite:`wdt-min-text` :cite:`wdt-min-window` :test:`test_watchdog.test_window`

Behavior that the documents do not mention
******************************************

.. claims::

   - **SPI:** in modes 1 and 3 with a divider of 4, the last received bit of a transfer is not stored. The buffer
     keeps its previous value there. :test:`test_registers_spi.test_last_bit`
   - **SPI:** a disabled chip select still follows ``CS_POL``.
     :test:`test_registers_spi.test_disabled_chip_select`
   - **SPI:** the divider is used without its lowest bit. :test:`test_registers_spi.test_divider`
   - **I2C:** without the STOP flag, a transfer ends with an additional START and a STOP.
     :test:`test_registers_i2c.test_stop_without_flag`
   - **I2C:** a read without a write before it never ends. :test:`test_registers_i2c.test_read_without_write`
   - **I2C:** ``I2C_INT_ACK_CMD`` in the command that starts a transfer suppresses the interrupt at its end.
     :test:`test_registers_i2c.test_interrupt_acknowledge`
   - **Timer:** a compare value of 0 gives the same pulse of one cycle as 1.
     :test:`test_registers_timer.test_compare_zero`
   - **Timer:** stopping the counter resets it to 0. :case:`registers.test_timer_stop_resets`
   - **ADC:** negative values are two's complement numbers. The value for
     :value:`test_registers_adc.test_negative_value applied .1f` was
     :value:`test_registers_adc.test_negative_value data`. :test:`test_registers_adc.test_negative_value`
   - **ADC:** ``ADC_AVG_DLY`` also delays single samples. :case:`registers.test_adc_delay_single_sample`
   - **Comparator:** the interrupt flag is also set while the interrupt is disabled, and the output of a disabled
     comparator is low. :test:`test_registers_comparator.test_flag_without_interrupt`
     :test:`test_registers_comparator.test_disabled_output`
   - **Watchdog:** there is no further reset while ``WDT_RESET`` is set.
     :test:`test_registers_watchdog.test_status_blocks_reset`
   - **Watchdog:** it keeps running while a debugger halts the core.
     :test:`test_registers_watchdog.test_halted_core`
   - **Boot:** the board does not start without the SPI EEPROM. :observed:`reset-without-eeprom`

Contradictions within the documents
***********************************

If a test shows which one is right, it is listed here as well.

.. claims::

   - **I2C:** the prescaler has 8 bits in the formula, but 16 bits in the text and the register map.
     :cite:`i2c-prescaler-field` :cite:`i2c-prescaler-width`
   - **I2C:** the read example says that ``0xD0`` sets ``I2C_INT_ACK_CMD``, which is bit 0.
     :cite:`i2c-read-example-ack`
   - **I2C:** the address range ends at ``0x4001001C``, but there is a register at ``0x40010020``. The register
     works. :cite:`i2c-map-end` :cite:`i2c-read-add-bytes` :test:`test_registers_i2c.test_read`
   - **SPI:** RM calls GPIO2_3 the SDI output and GPIO2_4 the SDO input. DS calls GPIO2_3 MISO and GPIO2_4 MOSI,
     but describes MISO as output and MOSI as input. GPIO2_3 is MISO and an input, and GPIO2_4 is MOSI and an
     output. :cite:`spi-sdi-pin` :cite:`spi-sdo-pin` :cite:`spi-miso-pin` :cite:`spi-miso-direction`
     :cite:`spi-mosi-direction` :test:`test_spi.test_target`
   - **SPI:** RM takes the SDI data from the write buffer. The write buffer is sent at MOSI.
     :cite:`spi-sdi-buffer` :test:`test_spi.test_target`
   - **SPI:** RM mentions the registers ``SYNC_CONFIG``, ``STROBE_MASK`` and ``SW_STROBE``, but does not describe
     them. :cite:`spi-strobe`
   - **Timer:** RM calculates with 36 MHz, although it names the 18 MHz oscillator as clock. The period of 29.1 ns
     does not match 36 MHz either, which has 27.8 ns. :cite:`timer-36mhz` :cite:`timer-raw-clock`
   - **Comparator:** the hysteresis is 37 mV in RM and 25 mV in DS. It was
     :value:`test_comparator.test_threshold[shell_cmp_hyst] hysteresis .1f`.
     :cite:`cmp-hysteresis-rm` :cite:`cmp-hysteresis-ds` :test:`test_comparator.test_threshold`
   - **Comparator:** the slow mode has a delay of 700 ns in the text and 465 ns in the table.
     :cite:`cmp-slow-text` :cite:`cmp-slow-table`
   - **Comparator:** the filter has 1 µs in the text and 700 ns in the table. :cite:`cmp-filter-text`
     :cite:`cmp-filter-table`
   - **Comparator:** ``CMP_TO_PDIN_REG`` has the offset ``0x2C`` in the table and ``0x28`` in the register
     description. :cite:`cmp-pdin-table` :cite:`cmp-pdin-register`
   - **Watchdog:** with the lock set, only ``WDT_EN`` can be changed according to the text, and nothing according to
     the table. On the hardware, writing 0 to ``WDT_EN`` has no effect. :cite:`wdt-lock-toggle`
     :cite:`wdt-lock-table` :test:`test_registers_watchdog.test_lock`
   - **Watchdog:** RM says that ``WD_INT`` is set before a reset, but describes it as an interrupt of the IO-Link
     watchdog. :cite:`wdt-interrupt-text` :cite:`wdt-interrupt-iolink`
   - **Clock:** MCLK is an input everywhere but in one table of DS. :cite:`clock-mclk-output`
     :cite:`clock-mclk-input`
   - **Clock:** MCLK can have 921 kHz to 29.5 MHz in RM, and 1.843 MHz to 14.74 MHz in DS. :cite:`clock-mclk-rm`
     :cite:`clock-mclk-ds`
   - **GPIO:** MCLK has the highest priority at GPIO2_0 in RM, and IRQ1 in DS. :cite:`gpio-priority-rm`
     :cite:`gpio-priority-ds`
   - **GPIO:** the description of ``GPIO1_PUD_DIS`` says that setting the bit enables the resistor, and its decoding
     that it disables it. The bit disables it. Another section calls the register ``GPIOx_PUDEN``.
     :cite:`gpio-pull-text` :cite:`gpio-pull-decode` :cite:`gpio-puden-name` :case:`gpio.test_pinctrl`
     :case:`gpio.test_pull`
   - **GPIO:** the pin description also lists a PWM output for GPIO1_6. RM only has GPIO1_3.
     :cite:`gpio-pwm-pin` :cite:`timer-output`
   - **GPIO:** DS counts 10 GPIOs in its highlights and 12 in the description. The device has 12.
     :cite:`gpio-count-10` :cite:`gpio-count-12` :test:`test_gpio.test_output`
   - **Memory:** the RAM ends at ``0x0007FFFF`` in a figure, which are 512 kB. The text has 64 kB.
     :cite:`ram-figure` :cite:`ram-size`
   - **Supply:** VL1 has at least 2.5 V in the table and 2.2 V in the pin description, and VL2 1.62 V and 1.65 V.
     :cite:`supply-vl1-table` :cite:`supply-vl1-pin` :cite:`supply-vl2-table` :cite:`supply-vl2-pin`
