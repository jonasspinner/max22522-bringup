# SPDX-License-Identifier: Apache-2.0

if(CONFIG_I2C_MAX22522_HYBRID)
  zephyr_library()
  zephyr_library_include_directories(${ZEPHYR_BASE}/drivers/i2c)
  zephyr_library_sources(drivers/i2c/i2c_max22522_hybrid.c)
endif()
