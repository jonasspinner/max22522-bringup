# SPDX-License-Identifier: Apache-2.0
#
# Sphinx configuration. The look comes from the Zephyr tree: its stylesheets and
# dark mode scripts are used directly from ${ZEPHYR_BASE}/doc/_static.

import os
import sys
from pathlib import Path

DOC_DIR = Path(__file__).resolve().parent
ZEPHYR_BASE = Path(os.environ.get("ZEPHYR_BASE", DOC_DIR.parents[1] / "zephyr")).resolve()
ZEPHYR_STATIC = ZEPHYR_BASE / "doc" / "_static"

if not ZEPHYR_STATIC.is_dir():
    raise RuntimeError(f"{ZEPHYR_STATIC} not found, run 'west update' or set ZEPHYR_BASE")

sys.path.insert(0, str(DOC_DIR / "_ext"))

# -- Project --------------------------------------------------------------

project = "MAX22522 bring-up"
author = "Jonas Spinner"
copyright = f"2026 {author}"

# -- General configuration ------------------------------------------------

extensions = [
    "sphinx_rtd_theme",
    "sphinx.ext.graphviz",
    "sphinx.ext.intersphinx",
    "sphinx_copybutton",
    "sphinx_tabs.tabs",
    # Shows the test results of evidence/
    "evidence",
    # Draws the boards and wires of wiring.yaml
    "wiring",
]

templates_path = ["_templates"]
exclude_patterns = ["_build", "_ext"]

pygments_style = "sphinx"
highlight_language = "none"

# Resolves :ref: targets that are not defined here against the upstream Zephyr
# documentation.
intersphinx_mapping = {"zephyr": ("https://docs.zephyrproject.org/latest", None)}

graphviz_output_format = "svg"

copybutton_prompt_text = r"\$ |uart:~\$ "
copybutton_prompt_is_regexp = True

# -- Options for HTML output ----------------------------------------------

html_theme = "sphinx_rtd_theme"
html_theme_options = {
    "prev_next_buttons_location": None,
    "navigation_depth": 6,
}
html_title = "MAX22522 bring-up documentation"
html_favicon = str(ZEPHYR_STATIC / "images" / "favicon.png")
html_static_path = [str(ZEPHYR_STATIC), "_static"]
html_last_updated_fmt = "%b %d, %Y"
html_domain_indices = False
html_show_sourcelink = False
html_show_sphinx = False


def _set_html_permalinks_icon(_, config):
    config.html_permalinks_icon = ""


def setup(app):
    app.add_css_file("css/custom.css")
    # The RTD theme sets a Font Awesome icon in its own setup(), Zephyr uses none.
    app.connect("config-inited", _set_html_permalinks_icon, priority=900)
