# SPDX-License-Identifier: Apache-2.0

SPHINXBUILD ?= sphinx-build
SPHINXOPTS  ?= -j auto
BUILDDIR    ?= _build

.PHONY: html clean

html:
	$(SPHINXBUILD) -b html -d $(BUILDDIR)/doctrees $(SPHINXOPTS) . $(BUILDDIR)/html

clean:
	rm -rf $(BUILDDIR)
