#!/usr/bin/env python3
"""\
Usages:
    epr             read last epub
    epr EPUBFILE    read EPUBFILE
    epr STRINGS     read matched STRINGS from history
    epr NUMBER      read file from history
                    with associated NUMBER

Options:
    -r              print reading history
    -d              dump epub
    -h, --help      print short, long help

Key Binding:
    Help             : ?
    Quit             : q
    Scroll down      : DOWN      j
    Scroll up        : UP        k
    Half screen up   : C-u
    Half screen dn   : C-d
    Page down        : PGDN      RIGHT   SPC
    Page up          : PGUP      LEFT
    Next chapter     : n
    Prev chapter     : p
    Beginning of ch  : HOME      g
    End of ch        : END       G
    Open image       : o
    Search           : /
    Next Occurrence  : n
    Prev Occurrence  : N
    Toggle width     : =
    Set width        : [count]=
    Vertical margins : [count]M
    Shrink           : -
    Enlarge          : +
    ToC              : TAB       t
    Metadata         : m
    Reading position : i
    Mark pos to n    : b[n]
    Jump to pos n    : `[n]
    Switch colorsch  : [default=0, dark=1, light=2]c
"""


__version__ = "2.4.15"
__license__ = "MIT"
__author__ = "Benawi Adha"
__email__ = "benawiadha@gmail.com"
__url__ = "https://github.com/wustho/epr"


import atexit
import curses
import zipfile
import hashlib
import sys
import re
import os
import posixpath
import urllib.parse
import textwrap
import unicodedata
import json
import tempfile
import shlex
import shutil
import subprocess
import xml.etree.ElementTree as ET
from contextlib import contextmanager
from itertools import zip_longest
from urllib.parse import unquote
from html.parser import HTMLParser
from difflib import SequenceMatcher as SM
from unicodedata import category, east_asian_width


# key bindings
SCROLL_DOWN = {curses.KEY_DOWN}
SCROLL_DOWN_J = {ord("j")}
SCROLL_UP = {curses.KEY_UP}
SCROLL_UP_K = {ord("k")}
HALF_DOWN = {4}
HALF_UP = {21}
PAGE_DOWN = {curses.KEY_NPAGE, ord("l"), ord(" "), curses.KEY_RIGHT}
PAGE_UP = {curses.KEY_PPAGE, ord("h"), curses.KEY_LEFT}
CH_NEXT = {ord("n")}
CH_PREV = {ord("p")}
CH_HOME = {curses.KEY_HOME, ord("g")}
CH_END = {curses.KEY_END, ord("G")}
SHRINK = ord("-")
WIDEN = ord("+")
WIDTH = ord("=")
MARGIN = ord("M")
META = {ord("m")}
TOC = {9, ord("\t"), ord("t")}
FOLLOW = {10}
QUIT = {ord("q"), 3, 27, 304}
HELP = {ord("?")}
POSITION = ord("i")
MARKPOS = ord("b")
JUMPTOPOS = ord("`")
COLORSWITCH = ord("c")


# colorscheme
# DARK/LIGHT = (fg, bg)
# -1 is default terminal fg/bg
DARK = (252, 235)
LIGHT = (239, 223)


# some global envs, better leave these alone
STATEFILE = ""
STATE = {}
LINEPRSRV = 0  # default = 2
COLORSUPPORT = False
SEARCHPATTERN = None
VWR = None
JUMPLIST = {}


def member_path(source, href):
    """Resolve an EPUB link against the XML document containing it."""
    if not href:
        return None
    try:
        link = urllib.parse.urlsplit(href)
    except ValueError:
        return None
    if link.scheme or link.netloc or not link.path:
        return None
    # ZIP names use forward slashes even on Windows. Decode only after
    # separating fragments so a literal %23 in a filename stays intact.
    return posixpath.normpath(posixpath.join(posixpath.dirname(source), unquote(link.path)))


class Epub:
    NS = {
        "DAISY": "http://www.daisy.org/z3986/2005/ncx/",
        "OPF": "http://www.idpf.org/2007/opf",
        "CONT": "urn:oasis:names:tc:opendocument:xmlns:container",
        "XHTML": "http://www.w3.org/1999/xhtml",
        "EPUB": "http://www.idpf.org/2007/ops"
    }

    def __init__(self, fileepub):
        self.path = os.path.abspath(fileepub)
        self.file = zipfile.ZipFile(fileepub, "r")
        cont = ET.parse(self.file.open("META-INF/container.xml"))
        self.rootfile = cont.find(
            "CONT:rootfiles/CONT:rootfile",
            self.NS
        ).attrib["full-path"]
        cont = ET.parse(self.file.open(self.rootfile))
        self.version = cont.getroot().get("version")
        self.toc = None
        for item in cont.findall("OPF:manifest/*", self.NS):
            if self.version == "2.0":
                is_toc = item.get("media-type") == "application/x-dtbncx+xml"
            else:
                is_toc = "nav" in item.get("properties", "").split()
            if is_toc:
                self.toc = member_path(self.rootfile, item.get("href"))
                break

        self.contents = []
        self.toc_entries = []

    def get_meta(self):
        meta = []
        # why self.file.read(self.rootfile) problematic
        cont = ET.fromstring(self.file.open(self.rootfile).read())
        for i in cont.findall("OPF:metadata/*", self.NS):
            if i.text is not None:
                meta.append([re.sub("{.*?}", "", i.tag), i.text])
        return meta

    def initialize(self):
        cont = ET.parse(self.file.open(self.rootfile)).getroot()
        manifest = {}
        for item in cont.findall("OPF:manifest/*", self.NS):
            path = member_path(self.rootfile, item.get("href"))
            if path and path != self.toc:
                manifest[item.get("id")] = path
        self.contents = [manifest[ref.get("idref")]
                         for ref in cont.findall("OPF:spine/OPF:itemref", self.NS)
                         if ref.get("idref") in manifest]

        # The spine determines reading order. Missing or incomplete
        # navigation labels should never make a chapter unreadable.
        labels = {}
        toc = None
        if self.toc:
            try:
                with self.file.open(self.toc) as nav:
                    toc = ET.parse(nav).getroot()
            except (KeyError, ET.ParseError):
                # A missing or malformed navigation file only costs us labels.
                pass
        if toc is not None:
            if self.version == "2.0":
                for point in toc.findall("DAISY:navMap//DAISY:navPoint", self.NS):
                    content = point.find("DAISY:content", self.NS)
                    if content is None:
                        continue
                    target = member_path(self.toc, content.get("src"))
                    name = point.findtext("DAISY:navLabel/DAISY:text", "", self.NS)
                    if target and name.strip():
                        labels.setdefault(target, name.strip())
            else:
                for anchor in toc.findall(
                        "XHTML:body//XHTML:nav[@EPUB:type='toc']//XHTML:a", self.NS):
                    target = member_path(self.toc, anchor.get("href"))
                    name = "".join(anchor.itertext()).strip()
                    if target and name:
                        labels.setdefault(target, name)
        self.toc_entries = [labels.get(path, "-") for path in self.contents]


def char_width(char):
    if category(char) in {"Mn", "Me", "Cf"}:
        return 0
    return 2 if east_asian_width(char) in {"W", "F"} else 1


def cell_width(text):
    return len(text) if text.isascii() else sum(map(char_width, text))


def fit_cells(text, width):
    """Clip a label without cutting a double-width character in half."""
    for pos, char in enumerate(text):
        width -= char_width(char)
        if width < 0:
            return text[:pos]
    return text


def wrap_cells(text, width):
    """Wrap paragraphs by terminal columns, keeping ordinary word wrapping."""
    if text.isascii() or all(char_width(c) == 1 for c in text):
        return textwrap.wrap(text, width)

    lines = []
    line = ""
    used = 0
    for word in re.findall(r"\s+|\S+", text.expandtabs()):
        if word.isspace():
            if line or (not lines and len(word) < width):
                line += " " * len(word)
                used += len(word)
            continue
        # Move a word that fits on its own line intact. Longer runs, e.g.
        # Chinese paragraphs without spaces, can break between characters.
        if line.strip() and width - used < cell_width(word) <= width:
            lines.append(line.rstrip())
            line, used = "", 0
        for char in word:
            size = char_width(char)
            if line and used + size > width:
                if line.rstrip():
                    lines.append(line.rstrip())
                line, used = "", 0
            line += char
            used += size
    if line.rstrip():
        lines.append(line.rstrip())
    return lines


class HTMLtoLines(HTMLParser):
    para = {"p", "div"}
    inde = {"q", "dt", "dd", "blockquote"}
    pref = {"pre"}
    bull = {"li"}
    cell_blocks = para | bull | pref | {"dt", "dd", "blockquote"}
    hide = {"script", "style", "head"}
    # hide = {"script", "style", "head", ", "sub}

    def __init__(self):
        HTMLParser.__init__(self)
        self.text = [""]
        self.imgs = []
        self.ishead = False
        self.isinde = False
        self.isbull = False
        self.ispref = False
        self.ishidden = False
        self.idhead = set()
        self.idinde = set()
        self.idbull = set()
        self.idpref = set()
        self.tables = {}
        self.table_depth = 0
        self.in_cell = False

    def handle_starttag(self, tag, attrs):
        if tag == "table" and not self.ishidden:
            if not self.table_depth:
                self.rows = []
                self.header = True
                self.text.append("")
            elif self.in_cell:
                self.handle_data(" ")
            self.table_depth += 1
            return
        if self.table_depth and tag not in self.hide:
            if self.table_depth == 1 and tag == "tr":
                self.rows.append([])
                self.in_cell = False
            elif self.table_depth == 1 and tag in {"td", "th"}:
                if not self.rows:
                    self.rows.append([])
                if len(self.rows) == 1 and (tag == "td" or dict(attrs).get("scope") == "row"):
                    self.header = False
                self.rows[-1].append("")
                self.in_cell = True
            elif self.in_cell and (tag in self.cell_blocks or tag in {"br", "td", "th", "tr"}):
                self.handle_data(" ")
            elif self.in_cell and tag in {"img", "image"}:
                for key, value in attrs:
                    if key == "src" or key.endswith("href"):
                        self.handle_data("[IMG:{}]".format(len(self.imgs)))
                        self.imgs.append(unquote(value))
                        break
            return
        if re.match("h[1-6]", tag) is not None:
            self.ishead = True
        elif tag in self.inde:
            self.isinde = True
        elif tag in self.pref:
            self.ispref = True
        elif tag in self.bull:
            self.isbull = True
        elif tag in self.hide:
            self.ishidden = True
        elif tag == "sup":
            self.text[-1] += "^{"
        elif tag == "sub":
            self.text[-1] += "_{"
        # NOTE: "img" and "image"
        # In HTML, both are startendtag (no need endtag)
        # but in XHTML both need endtag
        elif tag in {"img", "image"}:
            for i in attrs:
                if (tag == "img" and i[0] == "src")\
                   or (tag == "image" and i[0].endswith("href")):
                    self.text.append("[IMG:{}]".format(len(self.imgs)))
                    self.imgs.append(unquote(i[1]))

    def handle_startendtag(self, tag, attrs):
        if self.table_depth:
            self.handle_starttag(tag, attrs)
            self.handle_endtag(tag)
            return
        if tag == "br":
            self.text += [""]
        elif tag in {"img", "image"}:
            for i in attrs:
                if (tag == "img" and i[0] == "src")\
                   or (tag == "image" and i[0].endswith("href")):
                    self.text.append("[IMG:{}]".format(len(self.imgs)))
                    self.imgs.append(unquote(i[1]))
                    self.text.append("")

    def handle_endtag(self, tag):
        if self.table_depth and tag not in self.hide:
            if tag == "table":
                self.table_depth -= 1
                if not self.table_depth:
                    rows = [[" ".join(cell.split()) for cell in row]
                            for row in self.rows if row]
                    if rows:
                        self.tables[len(self.text)] = (rows, self.header)
                        # Preserve row and cell boundaries in the plain-text dump.
                        self.text.append("\n".join(" | ".join(row) for row in rows))
                    self.text.append("")
                    self.in_cell = False
                elif self.in_cell:
                    self.handle_data(" ")
            elif self.table_depth == 1 and tag in {"td", "th", "tr"}:
                self.in_cell = False
            elif self.in_cell and tag in self.cell_blocks:
                self.handle_data(" ")
            return
        if re.match("h[1-6]", tag) is not None:
            self.text.append("")
            self.text.append("")
            self.ishead = False
        elif tag in self.para:
            self.text.append("")
        elif tag in self.hide:
            self.ishidden = False
        elif tag in self.inde:
            if self.text[-1] != "":
                self.text.append("")
            self.isinde = False
        elif tag in self.pref:
            if self.text[-1] != "":
                self.text.append("")
            self.ispref = False
        elif tag in self.bull:
            if self.text[-1] != "":
                self.text.append("")
            self.isbull = False
        elif tag in {"sub", "sup"}:
            self.text[-1] += "}"
        elif tag in {"img", "image"}:
            self.text.append("")

    def handle_data(self, raw):
        if self.in_cell:
            if not self.ishidden:
                self.rows[-1][-1] += raw
            return
        if raw and not self.ishidden:
            if self.text[-1] == "":
                if self.ispref and not (self.ishead or self.isbull or self.isinde):
                    # Ignore leading blank lines without stripping code indentation.
                    tmp = re.sub(r"^\s*\n", "", raw)
                else:
                    tmp = raw.lstrip()
            else:
                tmp = raw
            if self.ispref:
                line = tmp
            else:
                line = re.sub(r"\s+", " ", tmp)
            self.text[-1] += line
            if self.ishead:
                self.idhead.add(len(self.text)-1)
            elif self.isbull:
                self.idbull.add(len(self.text)-1)
            elif self.isinde:
                self.idinde.add(len(self.text)-1)
            elif self.ispref:
                self.idpref.add(len(self.text)-1)

    def get_lines(self, width=0):
        text = []
        if width == 0:
            return self.text
        for n, i in enumerate(self.text):
            if n in self.tables:
                rows, header = self.tables[n]
                text += table_lines(rows, header, width) + [""]
                continue
            if n in self.idhead:
                for line in wrap_cells(i, width):
                    text.append(" " * ((width - cell_width(line)) // 2) + line)
                text.append("")
            elif n in self.idinde:
                text += ["   "+j for j in wrap_cells(i, width - 3)] + [""]
            elif n in self.idbull:
                tmp = wrap_cells(i, width - 3)
                text += [("   " if k else " - ")+j for k, j in enumerate(tmp)] + [""]
            elif n in self.idpref:
                tmp = i.rstrip().splitlines()
                wraptmp = []
                for line in tmp:
                    wraptmp += wrap_cells(line, width - 6) or [""]
                text += ["   "+j for j in wraptmp] + [""]
            else:
                text += wrap_cells(i, width) + [""]
        return text, self.imgs


def table_lines(rows, header, width):
    count = max(map(len, rows))
    budget = width - 3 * (count - 1)
    result = []
    if budget < count * 3:
        # Too many columns for this screen. Keep each record together.
        headings = rows[0] if header and len(rows) > 1 else []
        for row in rows[1:] if headings else rows:
            for i in range(max(len(row), len(headings))):
                cell = row[i] if i < len(row) else ""
                label = headings[i] + " | " if i < len(headings) else ""
                result.extend(wrap_cells(label + cell, width) or [""])
            result.append("-" * width)
        return result

    widths = [1] * count
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], cell_width(cell))
    # Give short columns their natural size and share the rest.
    for n, i in enumerate(sorted(range(count), key=widths.__getitem__)):
        widths[i] = min(widths[i], budget // (count - n))
        budget -= widths[i]

    for n, row in enumerate(rows):
        cells = [wrap_cells(cell, widths[i]) or [""] for i, cell in enumerate(row)]
        cells.extend([[""]] * (count - len(cells)))
        for line in zip_longest(*cells, fillvalue=""):
            parts = [s + " " * (widths[i] - cell_width(s)) for i, s in enumerate(line)]
            result.append(" | ".join(parts).rstrip())
        if n == 0 and header:
            result.append("-+-".join("-" * w for w in widths))
    return result


@contextmanager
def _history_lock():
    # The history file is replaced on each save, so lock a stable sibling.
    # Closing the handle releases the lock, including on process exit.
    with open(STATEFILE + ".lock", "a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def _read_history():
    try:
        with open(STATEFILE, "r") as f:
            return json.load(f)
    except FileNotFoundError:
        return {}


def loadstate():
    global STATE, STATEFILE
    legacy = None
    home = os.getenv("HOME")
    if home is not None:
        STATEFILE = os.path.join(home, ".epr")
        if os.path.isdir(os.path.join(home, ".config")):
            configdir = os.path.join(home, ".config", "epr")
            os.makedirs(configdir, exist_ok=True)
            legacy = STATEFILE
            STATEFILE = os.path.join(configdir, "config")
    elif os.getenv("USERPROFILE") is not None:
        STATEFILE = os.path.join(os.getenv("USERPROFILE"), ".epr")
    else:
        STATEFILE = os.devnull
        STATE = {}
        return

    STATEFILE = os.path.realpath(STATEFILE)
    # On Windows an open reader can prevent replacement. Serialize the
    # one-time migration too, including a recheck after taking the lock.
    if (legacy and os.path.isfile(legacy)) or (os.name == "nt" and os.path.exists(STATEFILE)):
        with _history_lock():
            if legacy and os.path.isfile(legacy):
                shutil.move(legacy, STATEFILE)
            STATE = _read_history()
    else:
        STATE = _read_history()


def restore_state(ebook):
    # The EPUB's ZIP directory already has checksums for every member,
    # including the package metadata. No need to decompress the book.
    entries = sorted((entry.filename, entry.file_size, entry.CRC)
                     for entry in ebook.file.infolist() if not entry.is_dir())
    book_id = hashlib.sha256(json.dumps(entries).encode("utf-8")).hexdigest()
    previous = next((path for path, state in STATE.items()
                     if state.get("book_id") == book_id), None)
    if previous == ebook.path:
        return STATE[previous]
    if previous is not None:
        saved = STATE.pop(previous)
    else:
        # Upgrade path-only entries on the next save. A known, different
        # book at a reused download path must start at the beginning.
        saved = STATE.get(ebook.path, {})
        if "book_id" in saved:
            saved = {}
    saved["book_id"] = book_id
    STATE[ebook.path] = saved
    return saved


def savestate(file, index, width, pos, pctg):
    global STATE
    if STATEFILE == os.devnull:
        return

    current = dict(STATE[file], lastread="1", index=str(index), width=str(width),
                   pos=str(pos), pctg=str(pctg))
    with _history_lock():
        # Other readers may have saved since this book was opened. Only
        # update our book, dropping its previous path after a rename.
        history = _read_history()
        for path, saved in list(history.items()):
            if path != file and current.get("book_id") and saved.get("book_id") == current["book_id"]:
                del history[path]
            else:
                saved["lastread"] = "0"
        history[file] = current

        # A failed write must not truncate the previous history.
        tmp = tempfile.NamedTemporaryFile(mode="w", dir=os.path.dirname(STATEFILE),
                                          delete=False)
        try:
            with tmp:
                json.dump(history, tmp, indent=4)
            os.replace(tmp.name, STATEFILE)
        except BaseException:
            os.unlink(tmp.name)
            raise
        STATE = history


class InsetPad:
    """Keep pad coordinates relative to the text area, not the terminal."""
    def __init__(self, pad, margin):
        self.pad = pad
        self.margin = margin

    def __getattr__(self, name):
        return getattr(self.pad, name)

    def refresh(self, y, x, top, left, bottom, right):
        return self.pad.refresh(y, x, top + self.margin, left, bottom + self.margin, right)


def pgup(pos, winhi, preservedline=0, c=1):
    if pos >= (winhi - preservedline) * c:
        return pos - (winhi - preservedline) * c
    else:
        return 0


def pgdn(pos, tot, winhi, preservedline=0,c=1):
    if pos + (winhi * c) <= tot - winhi:
        return pos + (winhi * c)
    else:
        pos = tot - winhi
        if pos < 0:
            return 0
        return pos


def pgend(tot, winhi):
    if tot - winhi >= 0:
        return tot - winhi
    else:
        return 0


def toc(stdscr, src, index):
    if not src:
        return None
    rows, cols = stdscr.getmaxyx()
    hi, wi = rows - 4, cols - 4
    Y, X = 2, 2
    oldindex = index
    toc = curses.newwin(hi, wi, Y, X)
    if COLORSUPPORT:
        toc.bkgd(stdscr.getbkgd())

    toc.box()
    toc.keypad(True)
    title = "Table of Contents" if wi - 3 >= 17 else "Contents"
    toc.addstr(1, 2, title)
    toc.addstr(2, 2, "-" * len(title))
    key_toc = 0

    totlines = len(src)
    toc.refresh()
    pad = curses.newpad(totlines, wi - 2 )
    if COLORSUPPORT:
        pad.bkgd(stdscr.getbkgd())

    pad.keypad(True)

    padhi = hi - 4
    y = 0
    if index in range(padhi//2, totlines - padhi//2):
        y = index - padhi//2 + 1
    span = []

    for n, i in enumerate(src):
        strs = fit_cells(i or "-", wi - 3)
        pad.addstr(n, 0, strs)
        span.append(max(1, cell_width(strs)))

    countstring = ""
    while key_toc not in TOC|QUIT:
        if countstring == "":
            count = 1
        else:
            count = int(countstring)
        if key_toc in range(48, 58): # i.e., k is a numeral
            countstring = countstring + chr(key_toc)
        else:
            if key_toc in SCROLL_UP|SCROLL_UP_K or key_toc in PAGE_UP:
                index -= count
                if index < 0:
                    index = 0
            elif key_toc in SCROLL_DOWN|SCROLL_DOWN_J or key_toc in PAGE_DOWN:
                index += count
                if index + 1 >= totlines:
                    index = totlines - 1
            elif key_toc in FOLLOW:
                # if index == oldindex:
                #     break
                return index
            # elif key_toc in PAGE_UP:
            #     index -= 3
            #     if index < 0:
            #         index = 0
            # elif key_toc in PAGE_DOWN:
            #     index += 3
            #     if index >= totlines:
            #         index = totlines - 1
            elif key_toc in CH_HOME:
                index = 0
            elif key_toc in CH_END:
                index = totlines - 1
            elif key_toc in {curses.KEY_RESIZE}|HELP|META:
                return key_toc
            countstring = ""

        while index not in range(y, y+padhi):
            if index < y:
                y -= 1
            else:
                y += 1

        for n in range(totlines):
            att = curses.A_REVERSE if index == n else curses.A_NORMAL
            pad.chgat(n, 0, span[n], pad.getbkgd() | att)

        pad.refresh(y, 0, Y + 3, X + 1, Y + hi - 2, X + wi - 2)
        key_toc = toc.getch()

    toc.clear()
    toc.refresh()
    return


def meta(stdscr, ebook):
    rows, cols = stdscr.getmaxyx()
    hi, wi = rows - 4, cols - 4
    Y, X = 2, 2
    meta = curses.newwin(hi, wi, Y, X)
    if COLORSUPPORT:
        meta.bkgd(stdscr.getbkgd())

    meta.box()
    meta.keypad(True)
    meta.addstr(1,2, "Metadata")
    meta.addstr(2,2, "--------")
    key_meta = 0

    mdata = []
    for i in ebook.get_meta():
        data = re.sub("<[^>]*>", "", i[1])
        data = re.sub("\t", "", data)
        mdata += wrap_cells(i[0].upper() + ": " + data, wi - 6)
    src_lines = mdata
    totlines = len(src_lines)

    pad = curses.newpad(totlines, wi - 2 )
    if COLORSUPPORT:
        pad.bkgd(stdscr.getbkgd())

    pad.keypad(True)
    for n, i in enumerate(src_lines):
        pad.addstr(n, 0, i)
    y = 0
    meta.refresh()
    pad.refresh(y,0, Y+4,X+4, rows - 5, cols - 6)

    padhi = rows - 5 - Y - 4 + 1

    while key_meta not in META|QUIT:
        if key_meta in SCROLL_UP|SCROLL_UP_K and y > 0:
            y -= 1
        elif key_meta in SCROLL_DOWN|SCROLL_DOWN_J and y < totlines - hi + 6:
            y += 1
        elif key_meta in PAGE_UP:
            y = pgup(y, padhi)
        elif key_meta in PAGE_DOWN:
            y = pgdn(y, totlines, padhi)
        elif key_meta in CH_HOME:
            y = 0
        elif key_meta in CH_END:
            y = pgend(totlines, padhi)
        elif key_meta in {curses.KEY_RESIZE}|HELP|TOC:
            return key_meta
        pad.refresh(y,0, 6,5, rows - 5, cols - 5)
        key_meta = meta.getch()

    meta.clear()
    meta.refresh()
    return


def help(stdscr):
    rows, cols = stdscr.getmaxyx()
    hi, wi = rows - 4, cols - 4
    Y, X = 2, 2
    help = curses.newwin(hi, wi, Y, X)
    if COLORSUPPORT:
        help.bkgd(stdscr.getbkgd())

    help.box()
    help.keypad(True)
    help.addstr(1,2, "Help")
    help.addstr(2,2, "----")
    key_help = 0

    src = re.search("Key Bind(\n|.)*", __doc__).group()
    src_lines = []
    for line in src.splitlines():
        if cell_width(line) > wi - 3:
            line = " ".join(line.split())
        src_lines.extend(wrap_cells(line, wi - 3) or [""])
    totlines = len(src_lines)

    pad = curses.newpad(totlines, wi - 2 )
    if COLORSUPPORT:
        pad.bkgd(stdscr.getbkgd())

    pad.keypad(True)
    for n, i in enumerate(src_lines):
        pad.addstr(n, 0, i)
    y = 0
    help.refresh()
    pad.refresh(y,0, Y + 3, X + 1, Y + hi - 2, X + wi - 2)

    padhi = hi - 4

    while key_help not in HELP|QUIT:
        if key_help in SCROLL_UP|SCROLL_UP_K and y > 0:
            y -= 1
        elif key_help in SCROLL_DOWN|SCROLL_DOWN_J and y < totlines - padhi:
            y += 1
        elif key_help in PAGE_UP:
            y = pgup(y, padhi)
        elif key_help in PAGE_DOWN:
            y = pgdn(y, totlines, padhi)
        elif key_help in CH_HOME:
            y = 0
        elif key_help in CH_END:
            y = pgend(totlines, padhi)
        elif key_help in {curses.KEY_RESIZE}|META|TOC:
            return key_help
        pad.refresh(y,0, Y + 3, X + 1, Y + hi - 2, X + wi - 2)
        key_help = help.getch()

    help.clear()
    help.refresh()
    return


def dots_path(curr, tofi):
    candir = curr.split("/")
    tofi = tofi.split("/")
    alld = tofi.count("..")
    t = len(candir)
    candir = candir[0:t-alld-1]
    try:
        while True:
            tofi.remove("..")
    except ValueError:
        pass
    return "/".join(candir+tofi)


def find_media_viewer():
    global VWR
    VWR = None
    try:
        command = shlex.split(os.getenv("EPR_IMAGE_VIEWER", ""))
    except ValueError:
        command = []  # Unmatched quotes: use automatic detection.
    if command and shutil.which(command[0]):
        VWR = ["gio", "open"] if command == ["gio"] else command
        return

    VWR_LIST = [
        "feh",
        "gio",
        "sxiv",
        "gnome-open",
        "gvfs-open",
        "xdg-open",
        "kde-open",
        "firefox"
    ]
    if sys.platform == "win32":
        # Windows opens images through their file association, without a viewer command.
        return
    elif sys.platform == "darwin":
        VWR = ["open"]
    else:
        for i in VWR_LIST:
            if shutil.which(i) is not None:
                VWR = [i]
                break

    if VWR is not None and VWR[0] in {"gio"}:
        VWR.append("open")


def _remove_image(path, retry=True):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except PermissionError:
        # A Windows viewer may still have the file open when the reader gets focus.
        if retry:
            atexit.register(_remove_image, path, False)


def open_media(scr, epub, src):
    sfx = os.path.splitext(src)[1]
    if sys.platform == "win32" and sfx.lower() not in {
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg",
        ".tif", ".tiff", ".avif", ".jfif"
    }:
        return 0
    fd, path = tempfile.mkstemp(suffix=sfx)
    try:
        with os.fdopen(fd, "wb") as tmp:
            tmp.write(epub.file.read(src))
        if sys.platform == "win32" and VWR is None:
            try:
                os.startfile(path)
            except OSError:
                # No associated image viewer. Return to the reader.
                return 0
        elif os.path.basename(VWR[0]) == "imgcat":
            # imgcat writes the image to the terminal. Wait on a clean window
            # so that reading a key does not repaint the chapter over it.
            preview = curses.newwin(0, 0)
            preview.keypad(True)
            preview.clear()
            preview.refresh()
            try:
                status = subprocess.call(VWR + [path], stderr=subprocess.DEVNULL)
            except OSError:
                # The executable or its interpreter may no longer be available.
                return 0
            if status == 0:
                key = preview.getch()
                if key == curses.KEY_RESIZE:
                    return key
            return 0  # Redraw the same page without acting on the dismiss key.
        else:
            try:
                subprocess.call(
                    VWR + [path],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL
                )
            except OSError:
                return 0
        return scr.getch()
    finally:
        _remove_image(path)


def draw_regex(stat, cols, query, cursor):
    # Keep the insertion point visible and leave the last cell unwritten:
    # curses raises an error when it writes to the bottom right corner.
    label = " Regex:"[:max(0, cols - 2)]
    room = cols - len(label) - 1

    def cells(char):
        if unicodedata.combining(char):
            return 0
        return 2 if unicodedata.east_asian_width(char) in "WF" else 1

    start = end = cursor
    # Show the character at the cursor too, when editing a long expression.
    reserve = cells(query[cursor]) if cursor < len(query) else 0
    while start and cells(query[start - 1]) + reserve <= room:
        start -= 1
        room -= cells(query[start])
    column = cols - 1 - room
    while end < len(query) and cells(query[end]) <= room:
        room -= cells(query[end])
        end += 1
    stat.erase()
    stat.addstr(0, 0, label, curses.A_REVERSE)
    stat.addstr(0, len(label), query[start:end])
    stat.move(0, column)
    stat.refresh()


def read_regex(stat, cols):
    query = ""
    cursor = 0
    while True:
        draw_regex(stat, cols, query, cursor)
        key = stat.get_wch()
        if key == "\x1b":
            return None
        if key == curses.KEY_RESIZE:
            return key
        if key in {"\n", "\r", curses.KEY_ENTER}:
            return query
        if key == curses.KEY_LEFT:
            cursor = max(0, cursor - 1)
        elif key == curses.KEY_RIGHT:
            cursor = min(len(query), cursor + 1)
        elif key == curses.KEY_HOME:
            cursor = 0
        elif key == curses.KEY_END:
            cursor = len(query)
        elif key in {"\b", "\x7f", curses.KEY_BACKSPACE}:
            if cursor:
                query = query[:cursor - 1] + query[cursor:]
                cursor -= 1
        elif key == curses.KEY_DC:
            query = query[:cursor] + query[cursor + 1:]
        elif isinstance(key, str) and key.isprintable():
            query = query[:cursor] + key + query[cursor:]
            cursor += 1


def searching(stdscr, pad, src, width, y, ch, tot):
    global SEARCHPATTERN
    rows, cols = stdscr.getmaxyx()
    x = (cols - width) // 2

    if SEARCHPATTERN is None:
        stat = curses.newwin(1, cols, rows-1, 0)
        if COLORSUPPORT:
            stat.bkgd(stdscr.getbkgd())
        stat.keypad(True)
        curses.echo(0)
        curses.curs_set(1)
        try:
            query = read_regex(stat, cols)
        finally:
            stat.clear()
            stat.refresh()
            curses.curs_set(0)
        if query is None:
            return None, y
        if query == curses.KEY_RESIZE:
            return curses.KEY_RESIZE, None
        SEARCHPATTERN = "/" + query

    if SEARCHPATTERN in {"?", "/"}:
        SEARCHPATTERN = None
        return None, y

    # Keep the input prompt at the bottom of the terminal, but scroll
    # matches within the same reading area as ordinary page turns.
    if isinstance(pad, InsetPad):
        rows -= 2 * pad.margin
        stdscr = stdscr.derwin(rows, cols, pad.margin, 0)

    found = []
    try:
        pattern = re.compile(SEARCHPATTERN[1:], re.IGNORECASE)
    except re.error:
        stdscr.addstr(rows-1, 0, "Invalid Regex!", curses.A_REVERSE)
        SEARCHPATTERN = None
        s = stdscr.getch()
        if s in QUIT:
            return None, y
        else:
            return s, None

    for n, i in enumerate(src):
        for j in pattern.finditer(i):
            found.append([n, cell_width(i[:j.start()]), cell_width(j.group())])

    if found == []:
        if SEARCHPATTERN[0] == "/" and ch + 1 < tot:
            return None, 1
        elif SEARCHPATTERN[0] == "?" and ch > 0:
            return None, -1
        else:
            s = 0
            while True:
                if s in QUIT:
                    SEARCHPATTERN = None
                    stdscr.clear()
                    stdscr.refresh()
                    return None, y
                elif s == ord("n") and ch == 0:
                    SEARCHPATTERN = "/"+SEARCHPATTERN[1:]
                    return None, 1
                elif s == ord("N") and ch +1 == tot:
                    SEARCHPATTERN = "?"+SEARCHPATTERN[1:]
                    return None, -1

                stdscr.clear()
                message = " Finished searching: " + SEARCHPATTERN[1:] + " "
                stdscr.addstr(rows-1, 0, fit_cells(message, cols - 1), curses.A_REVERSE)
                stdscr.refresh()
                draw_page(pad, src, width, y, rows - 1, ch, tot)
                pad.refresh(0, 0, 0, x, rows - 2, x + width)
                s = pad.getch()

    sidx = len(found) - 1
    if SEARCHPATTERN[0] == "/":
        if y > found[-1][0]:
            return None, 1
        for n, i in enumerate(found):
            if i[0] >= y:
                sidx = n
                break

    s = 0
    msg = " Searching: " + SEARCHPATTERN[1:] + " --- Res {}/{} Ch {}/{} ".format(
        sidx + 1,
        len(found),
        ch+1, tot)
    while True:
        if s in QUIT:
            SEARCHPATTERN = None
            stdscr.clear()
            stdscr.refresh()
            return None, y
        elif s == ord("n"):
            SEARCHPATTERN = "/"+SEARCHPATTERN[1:]
            if sidx == len(found) - 1:
                if ch + 1 < tot:
                    return None, 1
                else:
                    s = 0
                    msg = " Finished searching: " + SEARCHPATTERN[1:] + " "
                    continue
            else:
                sidx += 1
                msg = " Searching: " + SEARCHPATTERN[1:] + " --- Res {}/{} Ch {}/{} ".format(
                    sidx + 1,
                    len(found),
                    ch+1, tot)
        elif s == ord("N"):
            SEARCHPATTERN = "?"+SEARCHPATTERN[1:]
            if sidx == 0:
                if ch > 0:
                    return None, -1
                else:
                    s = 0
                    msg = " Finished searching: " + SEARCHPATTERN[1:] + " "
                    continue
            else:
                sidx -= 1
                msg = " Searching: " + SEARCHPATTERN[1:] + " --- Res {}/{} Ch {}/{} ".format(
                    sidx + 1,
                    len(found),
                    ch+1, tot)
        elif s == curses.KEY_RESIZE:
            return s, None

        line, column, length = found[sidx]
        page_height = rows - 1
        y = max(0, y + ((line - y) // page_height) * page_height)
        draw_page(pad, src, width, y, page_height, ch, tot)
        pad.chgat(line - y, column, length, pad.getbkgd() | curses.A_REVERSE)

        stdscr.clear()
        stdscr.addstr(rows-1, 0, fit_cells(msg, cols - 1), curses.A_REVERSE)
        stdscr.refresh()
        pad.refresh(0, 0, 0, x, rows - 2, x + width)
        s = pad.getch()


def draw_page(pad, lines, width, top, height, index, total):
    """Translate chapter line numbers to screen rows only for the visible page."""
    pad.erase()
    for n, i in enumerate(lines[top:top + height]):
        if re.fullmatch(r"\[IMG:[0-9]+\]", i):
            pad.addstr(n, width//2 - len(i)//2, i, curses.A_REVERSE)
        else:
            pad.addstr(n, 0, i)

    last = len(lines) - 1 - top
    if 0 <= last < height and not lines[-1]:
        if index == 0:
            suff = "     End --> "
        elif index == total - 1:
            suff = " <-- End     "
        else:
            suff = " <-- End --> "
        pad.addstr(last, width//2 - 7, suff, curses.A_REVERSE)


def reader(stdscr, ebook, index, width, y, pctg):
    k = 0 if SEARCHPATTERN is None else ord("/")
    rows, cols = stdscr.getmaxyx()
    requested = int(STATE.get(ebook.path, {}).get("margin", 0))
    # Leave space for text and the search status even after a resize.
    margin = max(0, min(requested, (rows - 3) // 2))
    rows -= 2 * margin
    x = (cols - width) // 2

    contents = ebook.contents
    toc_src = ebook.toc_entries
    chpath = contents[index]
    content = ebook.file.open(chpath).read()
    content = content.decode("utf-8")

    parser = HTMLtoLines()
    try:
        parser.feed(content)
        parser.close()
    except:
        pass

    src_lines, imgs = parser.get_lines(width)
    if not src_lines:
        src_lines = [""]
    totlines = len(src_lines)

    if y < 0 and totlines <= rows:
        y = 0
    elif pctg is not None:
        y = min(round(pctg*totlines), totlines - 1)
    else:
        y = y % totlines

    # ncurses cannot allocate a pad with more than 32767 rows.
    pad = curses.newpad(rows, width + 2)

    if COLORSUPPORT:
        pad.bkgd(stdscr.getbkgd())

    if margin:
        pad = InsetPad(pad, margin)
    pad.keypad(True)

    try:
        overlap = int(os.environ.get("EPR_PAGE_OVERLAP", LINEPRSRV))
    except ValueError:
        overlap = LINEPRSRV
    if not 0 <= overlap < rows:
        overlap = 0
    animate = os.environ.get("EPR_SMOOTH_SCROLL") == "1"
    countstring = ""
    svline = "dontsave"
    while True:
        previous = y
        if countstring == "":
            count = 1
        else:
            count = int(countstring)
        if k in range(48, 58): # i.e., k is a numeral
            countstring = countstring + chr(k)
        else:
            if k in QUIT:
                if k == 27 and countstring != "":
                    countstring = ""
                else:
                    savestate(ebook.path, index, width, y, y/totlines)
                    sys.exit()
            elif k in SCROLL_UP:
                if count > 1:
                    svline = y - 1
                if y >= count:
                    y -= count
                elif y == 0 and index != 0:
                    return -1, width, -rows, None
                else:
                    y = 0
            elif k in SCROLL_UP_K:
                if count > 1:
                    svline = y - 1
                if y >= count:
                    y -= count
            elif k in PAGE_UP:
                if y == 0 and index != 0:
                    return -1, width, -rows, None
                else:
                    y = pgup(y, rows, overlap, count)
            elif k in SCROLL_DOWN:
                if count > 1:
                    svline = y + rows - 1
                if y + count <= totlines - rows:
                    y += count
                elif y >= pgend(totlines, rows):
                    # Page Down can leave the last page only partially filled.
                    if index != len(contents)-1:
                        return 1, width, 0, None
                else:
                    y = pgend(totlines, rows)
            elif k in SCROLL_DOWN_J:
                if count > 1:
                    svline = y + rows - 1
                if y + count <= totlines - rows:
                    y += count
            elif k in PAGE_DOWN:
                if y + rows < totlines:
                    y += rows - overlap
                elif index != len(contents)-1:
                    return 1, width, 0, None
            elif k in HALF_UP:
                countstring = str(rows//2)
                k = list(SCROLL_UP)[0]
                continue
            elif k in HALF_DOWN:
                countstring = str(rows//2)
                k = list(SCROLL_DOWN)[0]
                continue
            elif k in CH_NEXT:
                if index + count < len(contents) - 1:
                    return count, width, 0, None
                if index + count >= len(contents) - 1:
                    return len(contents) - index - 1, width, 0, None
            elif k in CH_PREV:
                if index - count > 0:
                   return -count, width, 0, None
                elif index - count <= 0:
                   return -index, width, 0, None
            elif k in CH_HOME:
                y = 0
            elif k in CH_END:
                y = pgend(totlines, rows)
            elif k in TOC:
                fllwd = toc(stdscr, toc_src, index)
                if fllwd is not None:
                    if fllwd in {curses.KEY_RESIZE}|HELP|META:
                        k = fllwd
                        continue
                    return fllwd - index, width, 0, None
            elif k in META:
                k = meta(stdscr, ebook)
                if k in {curses.KEY_RESIZE}|HELP|TOC:
                    continue
            elif k in HELP:
                k = help(stdscr)
                if k in {curses.KEY_RESIZE}|META|TOC:
                    continue
            elif k == WIDEN and (width + count) < cols - 4:
                width += count
                return 0, width, 0, y/totlines
            elif k == SHRINK:
                width -= count
                if width < 20:
                    width = 20
                return 0, width, 0, y/totlines
            elif k == MARGIN:
                new_margin = count if countstring else int(not requested)
                STATE.setdefault(ebook.path, {})["margin"] = str(new_margin)
                return 0, width, y, None
            elif k == WIDTH:
                if countstring == "":
                    # if called without a count, toggle between 80 cols and full width
                    if width != 80 and cols - 4 >= 80:
                        return 0, 80, 0, y/totlines
                    else:
                        return 0, cols - 4, 0, y/totlines
                else:
                    width = count
                if width < 20:
                    width = 20
                elif width >= cols - 4:
                    width = cols - 4
                return 0, width, 0, y/totlines
            # elif k == ord("0"):
            #     if width != 80 and cols - 2 >= 80:
            #         return 0, 80, 0, y/totlines
            #     else:
            #         return 0, cols - 2, 0, y/totlines
            elif k == ord("/"):
                ks, idxs = searching(stdscr, pad, src_lines, width, y, index, len(contents))
                if ks in {curses.KEY_RESIZE, ord("/")}:
                    k = ks
                    continue
                elif SEARCHPATTERN is not None:
                    return idxs, width, 0, None
                elif idxs is not None:
                    y = idxs
            elif k == ord("o") and (sys.platform == "win32" or VWR is not None):
                gambar, idx = [], []
                for n, i in enumerate(src_lines[y:y+rows]):
                    img = re.search(r"(?<=\[IMG:)[0-9]+(?=\])", i)
                    if img is not None:
                        gambar.append(img.group())
                        idx.append(n)

                impath = ""
                if len(gambar) == 1:
                    impath = imgs[int(gambar[0])]
                elif len(gambar) > 1:
                    p, i = 0, 0
                    while p not in QUIT and p not in FOLLOW:
                        stdscr.move(margin + idx[i], x + width//2 + len(gambar[i]) + 1)
                        stdscr.refresh()
                        curses.curs_set(1)
                        p = pad.getch()
                        if p in SCROLL_DOWN or p in SCROLL_DOWN_J:
                            i += 1
                        elif p in SCROLL_UP or p in SCROLL_UP_K:
                            i -= 1
                        i = i % len(gambar)

                    curses.curs_set(0)
                    if p in FOLLOW:
                        impath = imgs[int(gambar[i])]

                if impath != "":
                    imgsrc = dots_path(chpath, impath)
                    k = open_media(pad, ebook, imgsrc)
                    continue
            elif k == MARKPOS:
                jumnum = pad.getch()
                if jumnum in range(49, 58):
                    JUMPLIST[chr(jumnum)] = [index, width, y, y/totlines]
                else:
                    k = jumnum
                    continue
            elif k == JUMPTOPOS:
                jumnum = pad.getch()
                if jumnum in range(49, 58) and chr(jumnum) in JUMPLIST.keys():
                    tojumpidxdiff = JUMPLIST[chr(jumnum)][0]-index
                    tojumpy = JUMPLIST[chr(jumnum)][2]
                    tojumpctg = None if JUMPLIST[chr(jumnum)][1] == width else JUMPLIST[chr(jumnum)][3]
                    return tojumpidxdiff, width, tojumpy, tojumpctg
                else:
                    k = jumnum
                    continue
            elif k == COLORSWITCH and COLORSUPPORT and countstring in {"", "0", "1", "2"}:
                if countstring == "":
                    count_color = curses.pair_number(stdscr.getbkgd())
                    if count_color not in {2, 3}: count_color = 1
                    count_color = count_color % 3
                else:
                    count_color = count
                stdscr.bkgd(curses.color_pair(count_color+1))
                return 0, width, y, None
            elif k == curses.KEY_RESIZE:
                savestate(ebook.path, index, width, y, y/totlines)
                if sys.platform == "win32":
                    # Ask PDCurses for the current size. Passing the previous
                    # dimensions here resizes the console back to the old page.
                    try:
                        curses.resize_term(0, 0)
                    except curses.error:
                        # Recent windows-curses already resizes on getch().
                        pass
                    rows, cols = stdscr.getmaxyx()
                else:
                    rows, cols = stdscr.getmaxyx()
                    curses.resize_term(rows, cols)
                if cols < 22 or rows < 12:
                    sys.exit("ERR: Screen was too small (min 22cols x 12rows).")
                if cols <= width + 4:
                    return 0, cols - 4, 0, y/totlines
                else:
                    return 0, width, y, None
            countstring = ""

        try:
            if animate and k in PAGE_UP | PAGE_DOWN and 1 < abs(y - previous) <= rows:
                # Bound the cost even on tall terminals. Never read a key here.
                step = (abs(y - previous) + 6) // 7
                try:
                    for offset in range(step, abs(y - previous), step):
                        top = previous + (offset if y > previous else -offset)
                        draw_page(pad, src_lines, width, top, rows, index, len(contents))
                        pad.refresh(0, 0, 0, x, rows - 1, x + width)
                        curses.napms(12)
                except curses.error:
                    pass  # Still draw the destination after a resize.
            stdscr.clear()
            stdscr.addstr(0, 0, countstring)
            if k in PAGE_DOWN and y > previous and x > 0:
                for row in range(previous + rows - y):
                    stdscr.addstr(margin + row, x - 1, "*")
            elif k in PAGE_UP and y < previous and x > 0:
                for row in range(previous - y, rows):
                    stdscr.addstr(margin + row, x - 1, "*")
            stdscr.refresh()
            draw_page(pad, src_lines, width, y, rows, index, len(contents))
            if k == POSITION:
                position = "Chapter {}/{}, lines {}-{}/{}".format(
                    index + 1, len(contents), y + 1, min(y + rows, totlines), totlines)
                if len(position) > width:
                    position = "{}/{} L{}/{}".format(index + 1, len(contents), y + 1, totlines)
                if len(position) > width:
                    position = "C{} L{}/{}".format(index + 1, y + 1, totlines)
                if len(position) > width:
                    position = "L{}/{}".format(y + 1, totlines)
                if len(position) > width:
                    position = "L{}".format(y + 1)
                pad.addnstr(rows - 1, 0, position.ljust(width), width, curses.A_REVERSE)
            if svline != "dontsave" and y <= svline < y + rows:
                pad.chgat(svline - y, 0, width, curses.A_UNDERLINE)
            pad.refresh(0, 0, 0, x, rows - 1, x + width)
        except curses.error:
            pass
        k = pad.getch()
        svline = "dontsave"


def preread(stdscr, file):
    global COLORSUPPORT

    curses.use_default_colors()
    try:
        curses.init_pair(1, -1, -1)
        curses.init_pair(2, DARK[0], DARK[1])
        curses.init_pair(3, LIGHT[0], LIGHT[1])
        COLORSUPPORT = True
    except:
        COLORSUPPORT  = False

    stdscr.keypad(True)
    curses.curs_set(0)
    stdscr.clear()
    rows, cols = stdscr.getmaxyx()
    stdscr.addstr(rows-1,0, "Loading...")
    stdscr.refresh()

    epub = Epub(file)

    saved = restore_state(epub)
    idx = int(saved.get("index", 0))
    width = int(saved.get("width", 80))
    y = int(saved.get("pos", 0))
    pctg = None

    if cols <= width + 4:
        width = cols - 4
        if "pctg" in saved:
            pctg = float(saved["pctg"])

    epub.initialize()
    find_media_viewer()

    while True:
        incr, width, y, pctg = reader(stdscr, epub, idx, width, y, pctg)
        idx += incr


def main():
    termc, termr = shutil.get_terminal_size()

    args = []
    if sys.argv[1:] != []:
        args += sys.argv[1:]

    if len({"-h", "--help"} & set(args)) != 0:
        hlp = __doc__.rstrip()
        if "-h" in args:
            hlp = re.search("(\n|.)*(?=\n\nKey)", hlp).group()
        print(hlp)
        sys.exit()

    if len({"-v", "--version", "-V"} & set(args)) != 0:
        print(__version__)
        print(__license__, "License")
        print("Copyright (c) 2019", __author__)
        print(__url__)
        sys.exit()

    if len({"-d"} & set(args)) != 0:
        args.remove("-d")
        dump = True
    else:
        dump = False

    loadstate()

    if args == []:
        file = next((path for path, state in STATE.items()
                     if state["lastread"] == "1" and os.path.isfile(path)), None)

        if not file:
            print(__doc__)
            sys.exit("ERROR: Found no last read file.")

    elif os.path.isfile(args[0]):
        file = args[0]

    else:
        val = cand = 0
        # A missing download may come back under a different name. Keep
        # its position but only offer existing paths in the history UI.
        history = [path for path in STATE if os.path.isfile(path)]
        for i in history:
            match_val = sum([j.size for j in SM(None, i.lower(), " ".join(args).lower()).get_matching_blocks()])
            if match_val >= val:
                val = match_val
                cand = i
        if len(args) == 1 and re.match(r"[0-9]+", args[0]) is not None:
            try:
                cand = history[int(args[0])-1]
                val = 1
            except IndexError:
                val = 0
        if val != 0 and len({"-r"} & set(args)) == 0:
            file = cand
        else:
            print("Reading history:")
            dig = len(str(len(history)+1))
            for n, i in enumerate(history):
                print(str(n+1).rjust(dig) + ("* " if STATE[i]["lastread"] == "1" else "  ") + i)
            if len({"-r"} & set(args)) != 0:
                sys.exit()
            else:
                print()
                sys.exit("ERROR: Found no matching history.")

    # ElementTree can hide a dynamic loader error behind "No module named expat".
    try:
        ET.XMLParser()
    except ImportError as exc:
        sys.exit("Cannot load Python's XML parser (pyexpat) with {}. "
                 "Check this Python installation and its Expat library. "
                 "Original error: {}".format(sys.executable, exc.__context__ or exc))

    if dump:
        epub = Epub(file)
        epub.initialize()
        for i in epub.contents:
            content = epub.file.open(i).read()
            content = content.decode("utf-8")
            parser = HTMLtoLines()
            try:
                parser.feed(content)
                parser.close()
            except:
                pass
            src_lines = parser.get_lines()
            # sys.stdout.reconfigure(encoding="utf-8")  # Python>=3.7
            for j in src_lines:
                sys.stdout.buffer.write((j+"\n\n").encode("utf-8"))
        sys.exit()

    else:
        if termc < 22 or termr < 12:
            sys.exit("ERR: Screen was too small (min 22cols x 12rows).")
        curses.wrapper(preread, file)


if __name__ == "__main__":
    main()
