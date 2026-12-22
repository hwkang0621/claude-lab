"""Read documents and split them into chunks.

Every reader yields Chunk objects in file order; the indexer links neighbours
(prev/next) inside one file. Doc ids look like `<source>:<path>#<anchor>`.

Readers:
- man:  roff man pages (plain or .gz), one chunk per .SH section
- rst:  reStructuredText (kernel Documentation), one chunk per heading
        Both split a text over PART_CHARS into parts: #DESCRIPTION, #DESCRIPTION~2, #DESCRIPTION~3, ...
- gir:  GObject Introspection XML, one chunk per function or type
- cdoc: C sources/headers, one chunk per /** doc comment */ before a function or macro (libnl),
        plus one chunk per non-static function definition in a .c file that has no doc comment
        (kind "source": signature and the first lines of its body)
"""
from __future__ import annotations

import fnmatch
import gzip
import os
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, replace
from typing import Iterable, Iterator

from .config import Source


@dataclass
class Chunk:
    doc_id: str
    source: str
    title: str
    path: str  # file path relative to its root, used for grouping neighbours
    text: str
    kind: str = "doc"  # doc: written documentation; source: code of a function that has no doc comment


class Unique:
    """Make anchors unique inside one file: NOTES, NOTES-2, ..."""

    def __init__(self) -> None:
        self.seen: dict[str, int] = {}

    def __call__(self, anchor: str) -> str:
        n = self.seen.get(anchor, 0) + 1
        self.seen[anchor] = n
        return anchor if n == 1 else f"{anchor}-{n}"


def _matches(rel: str, src: Source) -> bool:
    if src.include and not any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(os.path.basename(rel), g)
                               for g in src.include):
        return False
    if any(fnmatch.fnmatch(rel, g) or fnmatch.fnmatch(os.path.basename(rel), g) for g in src.exclude):
        return False
    return True


def _rel(full: str, base: str, pathmod=os.path) -> str:
    """Path of full relative to base, always with "/" so doc ids and exclude globs are the same on Windows."""
    return pathmod.relpath(full, base).replace(pathmod.sep, "/")


def _walk(root: str, suffixes: tuple[str, ...]) -> Iterator[tuple[str, str]]:
    """Yield (absolute path, path relative to root's parent) for matching files, sorted."""
    if os.path.isfile(root):
        if root.endswith(suffixes):
            yield root, os.path.basename(root)
        return
    base = os.path.dirname(os.path.normpath(root))
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            if name.endswith(suffixes):
                full = os.path.join(dirpath, name)
                yield full, _rel(full, base)


def _read_text(path: str) -> str:
    opener = gzip.open if path.endswith(".gz") else open
    with opener(path, "rb") as fh:
        data = fh.read()
    return data.decode("utf-8", errors="replace")


def _squeeze(text: str) -> str:
    lines = [ln.rstrip() for ln in text.splitlines()]
    out = "\n".join(lines)
    out = re.sub(r"\n{3,}", "\n\n", out)
    return out.strip()


# --------------------------------------------------------------------------- long texts

PART_CHARS = 3000  # below get_doc's default max_chars, so one call reads a part whole
_TAG_LINE_MAX = 100


def _starts_item(para: str) -> bool:
    """A list item: a short first line (option, sysctl name) with its description below it."""
    first, newline, _ = para.partition("\n")
    return bool(newline) and not para[0].isspace() and len(first) <= _TAG_LINE_MAX


def _cut_lines(para: str, limit: int) -> list[str]:
    """One paragraph over the limit: cut at line ends, or anywhere when a line itself is too long."""
    out: list[str] = []
    while len(para) > limit:
        cut = para.rfind("\n", 1, limit + 1)
        if cut > 0:
            out.append(para[:cut])
            para = para[cut + 1:]
        else:
            out.append(para[:limit])
            para = para[limit:]
    out.append(para)
    return out


def split_text(text: str, limit: int = PART_CHARS) -> list[str]:
    """Split at blank lines into parts of at most `limit` characters.

    A part ends before the last list item that would not fit whole, so an option keeps its
    description, unless that would leave the part less than a third full.
    """
    if len(text) <= limit:
        return [text]
    parts: list[str] = []
    cur: list[str] = []

    def size(paras: list[str]) -> int:
        return sum(len(p) for p in paras) + 2 * max(0, len(paras) - 1)

    for para in text.split("\n\n"):
        if len(para) > limit:
            if cur:
                parts.append("\n\n".join(cur))
            *whole, last = _cut_lines(para, limit)
            parts += whole
            cur = [last]
            continue
        if cur and size(cur) + 2 + len(para) > limit:
            cut = len(cur)
            if not _starts_item(para):
                for i in range(len(cur) - 1, 0, -1):
                    if size(cur[:i]) < limit // 3:
                        break
                    if _starts_item(cur[i]):
                        # Only when the item then fits together with this paragraph.
                        if size(cur[i:]) + 2 + len(para) <= limit:
                            cut = i
                        break
            parts.append("\n\n".join(cur[:cut]))
            cur = cur[cut:]
        cur.append(para)
    if cur:
        parts.append("\n\n".join(cur))
    return parts


def split_long(chunks: Iterable[Chunk]) -> Iterator[Chunk]:
    """The first part keeps the chunk's id; the following ones add ~2, ~3, ..."""
    for chunk in chunks:
        for n, part in enumerate(split_text(chunk.text), 1):
            yield chunk if part == chunk.text else replace(
                chunk, text=part, doc_id=chunk.doc_id if n == 1 else f"{chunk.doc_id}~{n}")


# --------------------------------------------------------------------------- man

_MAN_NAME = re.compile(r"^(?P<page>.+)\.(?P<sec>[1-9][a-z]*)(?:\.gz)?$")
_ROFF_SPECIAL = {
    "aq": "'", "dq": '"', "em": "--", "en": "-", "bu": "*", "lq": '"', "rq": '"', "oq": "'",
    "cq": "'", "hy": "-", "mi": "-", "co": "(c)", "rg": "(R)", "ti": "~", "ha": "^", "lB": "[",
    "rB": "]", "ga": "`", "at": "@", "sl": "/", "rs": "\\", "pl": "+", "eq": "=", "<=": "<=",
    ">=": ">=", "->": "->", "<-": "<-", "Fo": "<<", "Fc": ">>", "fo": "<", "fc": ">", "tm": "(TM)",
    "mu": "x", "di": "/", "+-": "+-", "de": " degrees", "bv": "|", "or": "|", "ba": "|",
}
_SKIP_MAN_SECTIONS = {"COLOPHON", "LIBRARY", "STANDARDS"}  # boilerplate in every page
_ALT_FONT = {"BR", "BI", "IB", "IR", "RB", "RI"}
_JOIN_FONT = {"B", "I", "SM", "SB"}
_BREAK = {"PP", "LP", "P", "TP", "TQ", "HP", "sp", "br", "RS", "RE", "nf", "fi", "EX", "EE", "in", "ti",
          "YS", "SY", "UE", "ME"}


def roff_inline(s: str) -> str:
    """Strip roff escapes from one line of text."""
    cut = s.find('\\"')
    if cut >= 0:
        s = s[:cut]
    s = s.replace("\\\\", "\x00").replace("\\e", "\x00")
    s = re.sub(r"\\f(\[[^\]]*\]|\(..|.)", "", s)
    s = re.sub(r"\\\[([^\]]+)\]", lambda m: _ROFF_SPECIAL.get(m.group(1), ""), s)
    s = re.sub(r"\\\((..)", lambda m: _ROFF_SPECIAL.get(m.group(1), ""), s)
    s = re.sub(r"\\\*(\[[^\]]*\]|\(..|.)",
               lambda m: {"(lq": '"', "(rq": '"', "R": "(R)", "(Tm": "(TM)"}.get(m.group(1), ""), s)
    s = re.sub(r"\\[sS][+-]?\d+", "", s)
    s = re.sub(r"\\[hvwoZbDlLxXNk]'[^']*'", "", s)
    s = re.sub(r"\\[nk](\(..|\[[^\]]*\]|.)", "", s)
    for esc, rep in (("\\-", "-"), ("\\&", ""), ("\\ ", " "), ("\\~", " "), ("\\0", " "), ("\\|", ""),
                     ("\\^", ""), ("\\:", ""), ("\\%", ""), ("\\c", ""), ("\\t", "\t"), ("\\.", "."),
                     ("\\'", "'"), ("\\`", "`")):
        s = s.replace(esc, rep)
    return s.replace("\x00", "\\")


def _roff_args(rest: str) -> list[str]:
    args, cur, quoted, i = [], "", False, 0
    while i < len(rest):
        ch = rest[i]
        if ch == '"':
            if quoted and i + 1 < len(rest) and rest[i + 1] == '"':
                cur += '"'
                i += 2
                continue
            quoted = not quoted
        elif ch in " \t" and not quoted:
            if cur:
                args.append(cur)
                cur = ""
        else:
            cur += ch
        i += 1
    if cur:
        args.append(cur)
    return [roff_inline(a) for a in args]


def parse_man(text: str) -> list[tuple[str, str]]:
    """Return [(section title, plain text)] for one man page.

    Filled text is joined into paragraphs; .nf/.EX blocks keep their lines; a .TP/.IP tag
    gets its own line.
    """
    sections: list[tuple[str, list[str]]] = []
    cur: list[str] | None = None
    in_def = False
    nofill = False
    tag_pending = False
    tbl = 0  # 0: outside table, 1: format lines, 2: data rows

    def emit(piece: str) -> None:
        nonlocal tag_pending
        if cur is None:
            return
        if nofill or tbl == 2 or tag_pending:
            cur.append(piece + "\n")
            tag_pending = False
        else:
            cur.append(piece + " ")

    for raw in text.splitlines():
        line = raw.rstrip("\n")
        if in_def:
            if line.startswith(".."):
                in_def = False
            continue
        if tbl == 1:
            if line.rstrip().endswith("."):
                tbl = 2
            continue
        if line.startswith((".", "'")):
            body = line[1:].lstrip()
            if body.startswith('\\"') or not body:
                continue
            parts = body.split(None, 1)
            name = parts[0]
            rest = parts[1] if len(parts) > 1 else ""
            if name in ("de", "de1", "am", "ig"):
                in_def = True
                continue
            if name == "TS":
                tbl = 1
                if cur is not None:
                    cur.append("\n")
                continue
            if name == "TE":
                tbl = 0
                continue
            if name == "SH":
                title = " ".join(_roff_args(rest)).strip().upper()
                cur = []
                sections.append((title, cur))
                nofill = tag_pending = False
                continue
            if cur is None:
                continue
            args = _roff_args(rest)
            if name == "SS":
                cur.append("\n\n" + " ".join(args) + "\n\n")
            elif name in _ALT_FONT:
                emit("".join(args))
            elif name in _JOIN_FONT:
                emit(" ".join(args))
            elif name in ("TP", "TQ"):
                cur.append("\n" if name == "TQ" else "\n\n")
                tag_pending = True
            elif name == "IP":
                cur.append("\n\n")
                if args:
                    cur.append(args[0] + "\n")
            elif name in ("nf", "EX"):
                cur.append("\n")
                nofill = True
            elif name in ("fi", "EE"):
                cur.append("\n")
                nofill = False
            elif name in ("SY", "UR", "MT"):
                cur.append("\n" + " ".join(args) + " ")
            elif name == "OP":
                emit("[" + " ".join(args) + "]")
            elif name in ("PP", "LP", "P", "HP", "sp"):
                cur.append("\n\n")
            elif name in _BREAK:
                cur.append("\n")
            continue
        if cur is None:
            continue
        if tbl == 2:
            line = line.replace("\t", " | ")
        if not line.strip() and not nofill:
            cur.append("\n\n")
            continue
        emit(roff_inline(line))
    out = []
    for title, pieces in sections:
        body = _squeeze("".join(pieces))
        body = re.sub(r"[ \t]+\n", "\n", body)
        if title and body:
            out.append((title, body))
    return out


def _anchor_upper(title: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "-", title).strip("-").upper() or "SECTION"


def read_man(src: Source) -> Iterator[Chunk]:
    sections = src.sections or [str(n) for n in range(1, 10)]
    for root in src.paths:
        for sec in sections:
            sec_dir = os.path.join(root, f"man{sec[0]}")
            if not os.path.isdir(sec_dir):
                continue
            for name in sorted(os.listdir(sec_dir)):
                m = _MAN_NAME.match(name)
                if not m or m.group("sec") != sec:
                    continue
                page_file = name[:-3] if name.endswith(".gz") else name
                if not _matches(page_file, src):
                    continue
                full = os.path.join(sec_dir, name)
                if os.path.islink(full):
                    continue  # alias (waitpid.2 -> wait.2); the target page is indexed under its own name
                try:
                    text = _read_text(full)
                except (OSError, EOFError, gzip.BadGzipFile):
                    continue
                stripped = text.strip()
                if stripped.startswith(".so ") and "\n" not in stripped:
                    continue  # alias page, its target is indexed on its own
                page, psec = m.group("page"), m.group("sec")
                uniq = Unique()
                for title, body in parse_man(text):
                    if title in _SKIP_MAN_SECTIONS:
                        continue
                    anchor = uniq(_anchor_upper(title))
                    yield Chunk(doc_id=f"{src.name}:{page_file}#{anchor}", source=src.name,
                                title=f"{page}({psec}) {title}", path=page_file, text=body)


# --------------------------------------------------------------------------- rst

_ADORN = set("=-~^\"'`*+#:._!$%&,;<>/?@\\|")
_RST_ROLE = re.compile(r":[\w:+.-]+:`([^`<]*?)(?:\s*<[^>]*>)?`")


def _is_adorn(line: str) -> bool:
    s = line.rstrip()
    return len(s) >= 3 and s[0] in _ADORN and s == s[0] * len(s)


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-") or "section"


def _rst_clean(text: str) -> str:
    out = []
    for line in text.splitlines():
        if re.match(r"^\.\. (SPDX-License-Identifier|_[^:]+:|\|)", line):
            continue
        line = _RST_ROLE.sub(r"\1", line)
        line = line.replace("``", "")
        out.append(line)
    return _squeeze("\n".join(out))


def parse_rst(text: str) -> list[tuple[str, str]]:
    """Return [(heading, body)] in order; text before the first heading is dropped."""
    lines = text.splitlines()
    heads: list[tuple[int, int, str]] = []  # (first line of heading block, first body line, title)
    i = 0
    while i < len(lines) - 1:
        cur, nxt = lines[i], lines[i + 1]
        if _is_adorn(cur) and i + 2 < len(lines) and lines[i + 1].strip() and _is_adorn(lines[i + 2]) \
                and lines[i + 2].rstrip()[0] == cur.rstrip()[0]:
            heads.append((i, i + 3, lines[i + 1].strip()))
            i += 3
            continue
        title = cur.strip()
        if title and not cur[:1].isspace() and not _is_adorn(cur) and _is_adorn(nxt) \
                and len(nxt.rstrip()) >= len(title) and (i == 0 or not lines[i - 1].strip()):
            heads.append((i, i + 2, title))
            i += 2
            continue
        i += 1
    out = []
    for n, (_, body_start, title) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        body = _rst_clean("\n".join(lines[body_start:end]))
        out.append((title, body))
    return out


def read_rst(src: Source) -> Iterator[Chunk]:
    for root in src.paths:
        for full, rel in _walk(root, (".rst", ".txt")):
            if not _matches(rel, src):
                continue
            try:
                text = _read_text(full)
            except OSError:
                continue
            sections = parse_rst(text)
            if not sections:
                continue
            doc_title = sections[0][0]
            uniq = Unique()
            for title, body in sections:
                if not body and title == doc_title:
                    continue
                shown = title if title == doc_title else f"{doc_title} > {title}"
                yield Chunk(doc_id=f"{src.name}:{rel}#{uniq(_slug(title))}", source=src.name,
                            title=f"{shown} ({rel})", path=rel, text=f"{title}\n\n{body}".strip())


# --------------------------------------------------------------------------- gir

_GI = "{http://www.gtk.org/introspection/core/1.0}"
_GC = "{http://www.gtk.org/introspection/c/1.0}"
_GLIB = "{http://www.gtk.org/introspection/glib/1.0}"
_TYPE_TAGS = ("class", "interface", "record", "union", "enumeration", "bitfield", "callback", "alias")
_FUNC_TAGS = ("function", "method", "constructor")


def _gir_doc(el: ET.Element) -> str:
    d = el.find(f"{_GI}doc")
    return _squeeze(d.text or "") if d is not None and d.text else ""


def _gir_ctype(el: ET.Element) -> str:
    for tag in ("type", "array"):
        t = el.find(f"{_GI}{tag}")
        if t is not None:
            return t.get(f"{_GC}type") or t.get("name") or "?"
    if el.find(f"{_GI}varargs") is not None:
        return "..."
    return "void"


def _gir_function(el: ET.Element, owner: str) -> tuple[str, str, str] | None:
    cid = el.get(f"{_GC}identifier")
    if not cid:
        return None
    ret = el.find(f"{_GI}return-value")
    ret_type = _gir_ctype(ret) if ret is not None else "void"
    params_el = el.find(f"{_GI}parameters")
    params, pdocs = [], []
    if params_el is not None:
        for p in params_el:
            if p.tag not in (f"{_GI}parameter", f"{_GI}instance-parameter"):
                continue
            pname = p.get("name", "")
            ptype = _gir_ctype(p)
            params.append("..." if ptype == "..." else f"{ptype} {pname}")
            notes = []
            if p.get("transfer-ownership"):
                notes.append(f"transfer {p.get('transfer-ownership')}")
            if p.get("direction") in ("out", "inout"):
                notes.append(p.get("direction"))
            if p.get("nullable") == "1" or p.get("allow-none") == "1":
                notes.append("nullable")
            note = f" ({', '.join(notes)})" if notes else ""
            pdoc = _gir_doc(p)
            pdocs.append(f"- {pname}{note}: {pdoc}".rstrip(": "))
    lines = [f"{ret_type} {cid} ({', '.join(params) or 'void'});"]
    doc = _gir_doc(el)
    if doc:
        lines += ["", doc]
    if pdocs:
        lines += ["", "Parameters:"] + pdocs
    if ret is not None and ret_type != "void":
        rnotes = []
        if ret.get("transfer-ownership"):
            rnotes.append(f"transfer {ret.get('transfer-ownership')}")
        if ret.get("nullable") == "1":
            rnotes.append("nullable")
        rdoc = _gir_doc(ret)
        lines += ["", f"Returns ({', '.join(rnotes)}): {rdoc}".replace(" ()", "")]
    for attr, label in (("version", "Since"), ("deprecated-version", "Deprecated since")):
        if el.get(attr):
            lines.append(f"{label}: {el.get(attr)}")
    kind = el.tag.replace(_GI, "")
    title = cid if not owner else f"{cid} ({owner} {kind})"
    return cid, title, "\n".join(lines)


def _gir_type(el: ET.Element) -> tuple[str, str, str] | None:
    ctype = el.get(f"{_GC}type") or el.get(f"{_GLIB}type-name")
    if not ctype:
        return None
    kind = el.tag.replace(_GI, "")
    lines = [f"{kind} {ctype}"]
    if el.get("parent"):
        lines[0] += f" : {el.get('parent')}"
    doc = _gir_doc(el)
    if doc:
        lines += ["", doc]
    members = [m for m in el if m.tag == f"{_GI}member"]
    if members:
        lines += ["", "Values:"] + [f"- {m.get(f'{_GC}identifier') or m.get('name')} = {m.get('value')}"
                                    + (f": {_gir_doc(m)}" if _gir_doc(m) else "") for m in members]
    methods = [m.get(f"{_GC}identifier") for m in el if m.tag in (f"{_GI}{t}" for t in _FUNC_TAGS)]
    methods = [m for m in methods if m]
    if methods:
        lines += ["", "Functions: " + ", ".join(methods)]
    signals = [s for s in el if s.tag == f"{_GLIB}signal"]
    if signals:
        lines += ["", "Signals:"] + [f"- {s.get('name')}: {_gir_doc(s).splitlines()[0] if _gir_doc(s) else ''}"
                                     .rstrip(": ") for s in signals]
    props = [p for p in el if p.tag == f"{_GI}property"]
    if props:
        lines += ["", "Properties: " + ", ".join(p.get("name", "") for p in props)]
    return ctype, f"{ctype} ({kind})", "\n".join(lines)


def read_gir(src: Source) -> Iterator[Chunk]:
    for root in src.paths:
        for full, rel in _walk(root, (".gir",)):
            if not _matches(rel, src):
                continue
            try:
                tree = ET.parse(full)
            except (ET.ParseError, OSError):
                continue
            stem = os.path.basename(full)[:-4]
            uniq = Unique()
            ns = tree.getroot().find(f"{_GI}namespace")
            if ns is None:
                continue
            for el in ns:
                tag = el.tag.replace(_GI, "")
                if tag in _FUNC_TAGS or tag == "function-macro":
                    got = _gir_function(el, "")
                    if got:
                        anchor, title, text = got
                        yield Chunk(f"{src.name}:{stem}#{uniq(anchor)}", src.name, title, stem, text)
                elif tag in _TYPE_TAGS:
                    got = _gir_type(el)
                    if got:
                        anchor, title, text = got
                        yield Chunk(f"{src.name}:{stem}#{uniq(anchor)}", src.name, title, stem, text)
                    owner = el.get(f"{_GC}type") or el.get("name", "")
                    for sub in el:
                        if sub.tag in (f"{_GI}{t}" for t in _FUNC_TAGS):
                            got = _gir_function(sub, owner)
                            if got:
                                anchor, title, text = got
                                yield Chunk(f"{src.name}:{stem}#{uniq(anchor)}", src.name, title, stem, text)
                elif tag == "constant":
                    ctype = el.get(f"{_GC}type") or el.get("name")
                    if ctype:
                        text = f"#define {ctype} {el.get('value', '')}"
                        doc = _gir_doc(el)
                        yield Chunk(f"{src.name}:{stem}#{uniq(ctype)}", src.name, f"{ctype} (constant)",
                                    stem, text + (f"\n\n{doc}" if doc else ""))


# --------------------------------------------------------------------------- cdoc

_DOC_COMMENT = re.compile(r"/\*\*(?![*<])(.*?)\*/", re.S)
_C_KEYWORDS = {"if", "while", "for", "switch", "return", "sizeof", "defined", "__attribute__", "typeof",
               "__typeof__", "alignof", "_Alignof", "offsetof"}


def _clean_comment(body: str) -> str:
    lines = []
    for ln in body.splitlines():
        ln = re.sub(r"^\s*\*( |$)?", "", ln)
        lines.append(ln.rstrip())
    return _squeeze("\n".join(lines))


def _declaration_after(text: str, pos: int) -> tuple[str, str] | None:
    """Find the function or macro the doc comment at `pos` documents: (name, declaration)."""
    tail = text[pos:pos + 800].lstrip()
    if not tail:
        return None
    if tail.startswith("#define"):
        m = re.match(r"#define\s+(\w+)(\([^)]*\))?", tail)
        return (m.group(1), m.group(0)) if m else None
    if tail.startswith("/*"):
        return None
    decl_lines = []
    for ln in tail.splitlines():
        if not ln.strip():
            break
        decl_lines.append(ln.strip())
        if "{" in ln or ";" in ln:
            break
    decl = " ".join(decl_lines).split("{")[0].strip()
    if decl.startswith("static ") or decl.startswith("#"):
        return None
    for m in re.finditer(r"(\w+)\s*\(", decl):
        if m.group(1) not in _C_KEYWORDS and not m.group(1).isupper():
            return m.group(1), decl.rstrip(";").strip() + ";"
    return None


def parse_cdoc(text: str) -> list[tuple[str, str, str]]:
    """Return [(anchor, title, body)] for documented functions, macros and @defgroup blocks."""
    out = []
    for m in _DOC_COMMENT.finditer(text):
        comment = _clean_comment(m.group(1))
        if not comment:
            continue
        grp = re.search(r"[@\\]defgroup\s+(\w+)\s*(.*)", comment)
        if grp:
            if len(comment) > 80:
                out.append((f"group-{grp.group(1)}", f"{grp.group(1)}: {grp.group(2).strip()}", comment))
            continue
        found = _declaration_after(text, m.end())
        if not found:
            continue
        name, decl = found
        out.append((name, name, f"{decl}\n\n{comment}"))
    return out


BODY_LINES = 60  # lines of a function body kept in a source chunk
_DEF_EXCLUDE = {"static", "typedef", "extern", "return", "else", "do", "case", "goto"}
_DEF_START = re.compile(r"^(?P<type>[A-Za-z_][\w \t*]*?[ \t*])?(?P<name>[A-Za-z_]\w*)\s*\(")


def parse_cdefs(text: str) -> list[tuple[str, str, str]]:
    """Return [(name, declaration, body)] for non-static function definitions at file level.

    Handles the return type on the same line (`int foo(...)`) or on the line before
    (`int\nfoo(...)`), parameters over several lines, and `{` on the same or the next line.
    The body runs to the first `}` in column 0 and is cut at BODY_LINES lines.
    """
    lines = text.splitlines()
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        m = _DEF_START.match(line)
        if not m or line[:1] in " \t#{}/*":
            i += 1
            continue
        name = m.group("name")
        head = []
        if m.group("type") is None:  # name alone: return type is on the line before
            prev = lines[i - 1].rstrip() if i else ""
            if not prev or prev[:1] in " \t#/*}" or prev.endswith((";", "{", "}", ",", "*/", ")")):
                i += 1
                continue
            head.append(prev.strip())
        type_words = re.findall(r"\w+", " ".join(head) + " " + (m.group("type") or ""))
        if not type_words or _DEF_EXCLUDE & set(type_words) or name in _C_KEYWORDS or name.isupper():
            i += 1
            continue
        # collect the parameter list until the parentheses balance
        depth, j, decl = 0, i, []
        while j < len(lines):
            decl.append(lines[j].strip())
            depth += lines[j].count("(") - lines[j].count(")")
            if depth <= 0:
                break
            j += 1
        if depth > 0:
            break
        after = lines[j][lines[j].rfind(")") + 1:].strip()
        k = j
        if not after and j + 1 < len(lines) and lines[j + 1].startswith("{"):
            k, after = j + 1, "{"
        if not after.startswith("{") and not re.match(r"^__attribute__\s*\(\(.*\)\)\s*\{?$", after):
            i = j + 1  # a prototype (`;`) or something that is not a definition
            continue
        if not after.endswith("{"):
            if k + 1 < len(lines) and lines[k + 1].startswith("{"):
                k += 1
            else:
                i = j + 1
                continue
        end = k + 1
        while end < len(lines) and lines[end].rstrip() != "}":
            if lines[end].startswith(("static ", "int ", "void ", "struct ")):
                break  # ran into the next definition: the braces did not close in column 0
            end += 1
        if end >= len(lines) or lines[end].rstrip() != "}":
            i = k + 1
            continue
        body_lines = lines[k:end + 1]
        if len(body_lines) > BODY_LINES:
            body_lines = body_lines[:BODY_LINES] + [f"\t/* ... {len(body_lines) - BODY_LINES} more lines */", "}"]
        signature = " ".join(head + decl)
        signature = signature[:signature.rfind(")") + 1]
        signature = re.sub(r"\s+", " ", signature).replace("( ", "(").replace(" )", ")") + ";"
        out.append((name, signature, "\n".join(body_lines)))
        i = end + 1
    return out


def read_cdoc(src: Source) -> Iterator[Chunk]:
    """Doc comment chunks first, file by file; then source chunks for functions no comment covers.

    A function documented anywhere in the source (often in its header) gets no source chunk,
    so a name never has both a doc and a source chunk inside one source.
    """
    documented: set[str] = set()
    defs: list[tuple[str, list[tuple[str, str, str]]]] = []
    for root in src.paths:
        for full, rel in _walk(root, (".c", ".h")):
            if not _matches(rel, src):
                continue
            try:
                text = _read_text(full)
            except OSError:
                continue
            uniq = Unique()
            for anchor, title, body in parse_cdoc(text):
                documented.add(anchor)
                yield Chunk(f"{src.name}:{rel}#{uniq(anchor)}", src.name, f"{title} ({rel})", rel, body)
            if src.undocumented and rel.endswith(".c"):
                defs.append((rel, parse_cdefs(text)))
    for rel, found in defs:
        uniq = Unique()
        for name, signature, body in found:
            if name in documented:
                continue
            anchor = uniq(name)
            text = f"{signature}\n\n(No doc comment in the source; the definition's body follows.)\n{body}"
            yield Chunk(f"{src.name}:{rel}#{anchor}", src.name, f"{name} ({rel})", rel, text, kind="source")


READERS = {"man": read_man, "rst": read_rst, "gir": read_gir, "cdoc": read_cdoc}


def read_source(src: Source) -> Iterable[Chunk]:
    chunks = READERS[src.type](src)
    # gir and cdoc chunks are one function or type each and stay whole.
    return split_long(chunks) if src.type in ("man", "rst") else chunks
