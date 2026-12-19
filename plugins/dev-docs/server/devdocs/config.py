"""Where the config and index live, and how sources are configured.

Config: ${XDG_CONFIG_HOME:-~/.config}/claude-lab/dev-docs.toml, e.g.

    [[sources]]
    name = "man"            # first part of every doc id: man:rtnetlink.7#DESCRIPTION
    type = "man"            # man | rst | gir | cdoc
    paths = ["/usr/share/man"]
    sections = ["2", "3", "7", "8"]   # man only

Relative paths are resolved against the config file's folder; "~" is expanded.
Optional per source: include = ["glob", ...], exclude = ["glob", ...] matched
against the path relative to each root. cdoc only: undocumented = false skips
functions that have no /** */ comment (by default their .c definition is indexed).
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field

SOURCE_TYPES = ("man", "rst", "gir", "cdoc")

DEFAULT_SOURCES_TOML = """\
# dev-docs sources. Run `dev-docs index` after changing this file.
# Each source: name (doc id prefix), type (man | rst | gir | cdoc), paths.

[[sources]]
name = "man"
type = "man"
paths = ["/usr/share/man"]
sections = ["2", "3", "7", "8"]

# Kernel networking docs from a local kernel tree (rst, split by heading).
# [[sources]]
# name = "kernel"
# type = "rst"
# paths = ["~/src/linux/Documentation/networking",
#          "~/src/linux/Documentation/userspace-api/netlink"]

# libnl doc comments from a libnl checkout at the version you use (see the plugin README).
# Keep the version in the name and folder: results then show which version a hit is from.
# [[sources]]
# name = "libnl-3.9"
# type = "cdoc"
# paths = ["~/docs/libnl-3.9.0"]
# exclude = ["*/tests/*", "*/python/*"]

# GLib/GIO from GObject Introspection XML (needs libglib2.0-dev / gobject-introspection data).
# [[sources]]
# name = "gir"
# type = "gir"
# paths = ["/usr/share/gir-1.0/GLib-2.0.gir", "/usr/share/gir-1.0/Gio-2.0.gir"]
"""


class ConfigError(Exception):
    pass


@dataclass
class Source:
    name: str
    type: str
    paths: list[str]
    sections: list[str] = field(default_factory=list)
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    undocumented: bool = True  # cdoc: also index functions without a doc comment, from their definition


def _env_dir(var: str, fallback: str) -> str:
    value = os.environ.get(var, "")
    return value if value else os.path.expanduser(fallback)


def config_path() -> str:
    return os.path.join(_env_dir("XDG_CONFIG_HOME", "~/.config"), "claude-lab", "dev-docs.toml")


def index_dir() -> str:
    override = os.environ.get("DEV_DOCS_INDEX", "")
    if override:
        return os.path.expanduser(override)
    return os.path.join(_env_dir("XDG_CACHE_HOME", "~/.cache"), "claude-lab", "dev-docs")


def parse_sources(text: str, base_dir: str) -> list[Source]:
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(f"config is not valid TOML: {exc}") from exc
    raw = data.get("sources")
    if not isinstance(raw, list) or not raw:
        raise ConfigError("config needs at least one [[sources]] table")
    seen: set[str] = set()
    out: list[Source] = []
    for i, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ConfigError(f"sources #{i} is not a table")
        name = item.get("name")
        kind = item.get("type")
        paths = item.get("paths")
        if not isinstance(name, str) or not name or not all(c.isalnum() or c in "-_." for c in name):
            raise ConfigError(f"sources #{i}: name must be letters, digits, '-', '_' or '.'")
        if name in seen:
            raise ConfigError(f"sources #{i}: duplicate name {name!r}")
        seen.add(name)
        if kind not in SOURCE_TYPES:
            raise ConfigError(f"source {name!r}: type must be one of {', '.join(SOURCE_TYPES)}")
        if isinstance(paths, str):
            paths = [paths]
        if not isinstance(paths, list) or not paths or not all(isinstance(p, str) for p in paths):
            raise ConfigError(f"source {name!r}: paths must be a list of strings")
        resolved = []
        for p in paths:
            p = os.path.expanduser(p)
            if not os.path.isabs(p):
                p = os.path.normpath(os.path.join(base_dir, p))
            resolved.append(p)

        def str_list(key: str) -> list[str]:
            v = item.get(key, [])
            if isinstance(v, str):
                v = [v]
            if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
                raise ConfigError(f"source {name!r}: {key} must be a list of strings")
            return v

        undocumented = item.get("undocumented", True)
        if not isinstance(undocumented, bool):
            raise ConfigError(f"source {name!r}: undocumented must be true or false")
        out.append(Source(name=name, type=kind, paths=resolved,
                          sections=str_list("sections"), include=str_list("include"),
                          exclude=str_list("exclude"), undocumented=undocumented))
    return out


def load_sources(path: str | None = None) -> tuple[list[Source], str]:
    """Return (sources, where they came from). Without a config file, use the built-in man default."""
    path = path or config_path()
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            return parse_sources(fh.read(), os.path.dirname(os.path.abspath(path))), path
    return parse_sources(DEFAULT_SOURCES_TOML, os.getcwd()), "built-in default (man pages only)"
