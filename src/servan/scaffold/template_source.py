"""The template that ships inside the servan package."""
from __future__ import annotations

import importlib.resources

from .base import TemplateSource


class PackagedTemplateSource(TemplateSource):
    def read_files(self) -> dict[str, bytes]:
        template = importlib.resources.files("servan") / "template"
        with importlib.resources.as_file(template) as root:
            return {path.relative_to(root).as_posix(): path.read_bytes()
                    for path in sorted(root.rglob("*")) if path.is_file()}
