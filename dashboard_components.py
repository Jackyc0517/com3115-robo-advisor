"""Register local Streamlit components once per asset revision."""
from functools import lru_cache
from pathlib import Path

import streamlit.components.v2 as components


@lru_cache(maxsize=3)
def _register(name, html, css, js):
    return components.component(name, html=html, css=css, js=js)


def local_component(name, folder, stem, *, scripts_before=(), styles_after=()):
    directory = Path(__file__).with_name(folder)

    def read(filename):
        return (directory / filename).read_text(encoding="utf-8")

    scripts = (*scripts_before, f"{stem}.js")
    styles = (f"{stem}.css", *styles_after)
    return _register(name, read(f"{stem}.html"), "\n".join(map(read, styles)), "\n;\n".join(map(read, scripts)))


def mount_dashboard_motion():
    script = Path(__file__).with_name("dashboard_motion.js").read_text(encoding="utf-8")
    component = _register("portfolio_desk_motion", None, None, script)
    component(key="desk_motion", height=0, isolate_styles=False)
