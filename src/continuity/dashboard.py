"""Render one read-only file. There is no server, callback or external resource."""

import base64
import hashlib
from importlib.resources import files

from .base import canonical, timestamp
from .project import Project


def _sha(text: str) -> str:
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode("ascii")


def render(project: Project, *, task: str, budget: int | None = None) -> str:
    view, bundle = project.presentation(task, budget=budget)
    data = canonical(
        {
            "view": view,
            "generated": timestamp(),
            "focus": bundle.document["task"],
            "bundle": bundle.text,
            "tokens": bundle.tokens,
            "budget": bundle.document["meter"]["budget"],
            "omitted": bundle.document["omitted"],
            "counter": bundle.document["meter"]["name"],
        }
    )
    safe = data.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    root = files("continuity").joinpath("web")
    css = root.joinpath("style.css").read_text(encoding="utf-8")
    script = root.joinpath("app.js").read_text(encoding="utf-8")
    return (
        root.joinpath("page.html")
        .read_text(encoding="utf-8")
        .replace("{{CSS_HASH}}", _sha(css))
        .replace("{{JS_HASH}}", _sha(script))
        .replace("{{CSS}}", css)
        .replace("{{JS}}", script)
        .replace("{{DATA}}", safe)
    )
