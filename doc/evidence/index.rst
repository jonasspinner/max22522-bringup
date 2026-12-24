.. _evidence:

Evidence
########

The evidence for the statements in :ref:`driver-validation`. These pages are generated from the files in
``evidence/`` of this repository:

- ``results.json`` and ``files/``: results, measured values and recorded signals of one complete run of the hardware
  tests. ``tests/hardware/export_evidence.py`` creates them, and only accepts runs without failures and without
  uncommitted changes.
- ``references.yaml``: quotes of the documents. ``ref/check_references.py`` checks that they are on the given pages.
- ``observations.yaml``: observations by hand.

.. evidence-versions::

The tree identifies the tested files and stays the same if only the message of a commit changes.

.. toctree::
   :maxdepth: 1

   adc
   clock_control
   comparator
   counter
   dac
   gpio
   hwinfo
   i2c
   led
   pwm
   sensor
   spi
   watchdog
   documents
   observations

Repeat all tests and replace the evidence:

.. code-block:: console

   source .venv/bin/activate
   cd max22522-bringup/tests/hardware
   python run.py --build
   python export_evidence.py ../../test-results/<date and time>
