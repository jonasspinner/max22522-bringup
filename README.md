# MAX22522 bring-up

West manifest repository and Zephyr module for the MAX22522 Zephyr SoC port,
together with the material that does not belong in the Zephyr tree.

## Workspace

```
max22522-ws/
├── .venv/              Python environment (west, Zephyr requirements)
├── max22522-bringup/   this repository, the west manifest
├── zephyr/             Zephyr, branch with the SoC port
└── modules/            cmsis, cmsis_6, hal_adi, hal_stm32, segger
```

Set up from scratch:

```
mkdir max22522-ws && cd max22522-ws
git clone https://github.com/jonasspinner/max22522-bringup.git
python3 -m venv .venv && source .venv/bin/activate
pip install west
west init -l max22522-bringup
west update
west packages pip --install
```

## Contents

- `apps/`: firmware for the test setup.

  - `logic_analyzer/`: logic analyzer and signal source for a Nucleo H563ZI.
  - `evkit_shell/`: shell for the MAX22522EVKIT, controlled by the hardware tests.

- `doc/`: Sphinx documentation, styled like the Zephyr docs. `doc/_ext/evidence.py` shows the files of
  `evidence/` in it.
- `evidence/`: test results, quotes of the documents and observations that support the driver
  documentation.
- `drivers/`, `dts/`: alternative I2C driver with software fallback, and devicetree overlays to
  select the I2C driver.
- `ref/`: `download.sh` fetches the datasheet and user guides, `pdf2md.py` converts
  them to Markdown. The results are not under version control.
- `samples/`: test applications for the MAX22522.
- `zephyr/patches/`: changes of Zephyr that are not in its branch, for `samples/display` and
  `samples/live_values`. Apply them with `west patch -sm max22522-bringup apply`.
- `tests/gpio/`: GPIO and pinctrl tests that run on the MAX22522 without wires.
- `tests/clock/`: tests of the clock control driver with the PLL and the raw oscillator.
- `tests/adc/`, `tests/dac/`: ADC and DAC tests that run on the MAX22522 without wires.
- `tests/counter/`, `tests/led/`, `tests/die_temp/`: tests of these drivers that run on the MAX22522
  without wires.
- `tests/i2c/`: I2C tests with the EEPROM of the MAX22522EVKIT, for all drivers.
- `tests/spi/`: SPI tests that read from the SPI EEPROM of the MAX22522EVKIT.
- `tests/registers/`: tests of the ADC and the timer without the drivers.
- `tests/hardware/`: host-side tests that use the Nucleo as measuring instrument. `run.py` builds and runs
  all tests.
- `zephyr/module.yml`: makes this repository a Zephyr module, with `CMakeLists.txt`
  and `Kconfig` in the root.

Planned:

- more `apps/`: I2C target, ...

## Build

```
source .venv/bin/activate
west build -b native_sim max22522-bringup/samples/hello_world
```

## Documentation

```
source .venv/bin/activate
pip install -r max22522-bringup/doc/requirements.txt
make -C max22522-bringup/doc html
```

The result is in `doc/_build/html/index.html`. Pushes to `main` are published
to GitHub Pages by `.github/workflows/doc.yml`.
