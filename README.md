# `$ epr`

![Screenshot](https://raw.githubusercontent.com/wustho/epr/master/screenshot.png)

Terminal/CLI Epub reader written in Python 3.6 with features:

- Remembers last read file (just run `epr` without any argument)
- Remembers your reading position when an EPUB is renamed or downloaded again
  under a different name. The most recently opened path is used for history.
  Saved state lives in `$HOME/.config/epr/config` or `$HOME/.epr`.
- Adjustable text area width
- Adaptive to terminal resize
- Supports EPUB3 (no audio support)
- Secondary vim-like bindings
- Supports opening images
- Renders basic HTML tables with aligned columns and wrapped cells. On narrow
  screens, wide tables are shown one record at a time. The plain-text dump
  separates cells with `|`. Nested tables are flattened and merged cells
  are shown once, without reproducing their visual spans.
- Dark/Light colorscheme (depends on terminal color capability)

## Limitations

- Minimum width: 22 cols
- Supports regex search only
- Supports only horizontal left-to-right text
- Chinese and other wide characters use two terminal columns for wrapping.
  Joined emoji and characters with ambiguous widths can still vary by terminal.
- Doesn't support hyperlinks
- <sup>Superscript</sup> and <sub>subscript</sub> displayed as `^{Superscript}` and `_{subscript}`.
- Some known issues mentioned below

## Dependencies

- Windows: `windows-curses`

## Installation

  - On Debian 12 (Bookworm) and 13 (Trixie), install `pipx` with apt and run
    the remaining commands as your regular user. This gives epr its own Python
    environment.

    ```shell
    $ sudo apt install pipx
    $ pipx install epr-reader
    $ pipx ensurepath
    ```

    Open a new terminal, then check `command -v epr` and `epr -v`. If a
    distribution upgrade breaks an existing pipx installation, check
    `pipx list` for `epr-reader` and run `pipx reinstall epr-reader` to
    rebuild its environment. If the shell still finds an older launcher,
    check the order of directories in your `PATH`. Your reading history is
    stored separately from the pipx environment.

  - Via PyPI

    ```shell
    $ pip3 install epr-reader
    ```

  - Via Pip+Git

    ```shell
    $ pip3 install git+https://github.com/wustho/epr.git
    ```

  - Via [Homebrew](https://formulae.brew.sh/formula/epr) for macOS or Linux

    ```shell
    $ brew install epr
    ```

  - Via Chocolatey

    Maintained by [cybercatgurrl](https://github.com/cybercatgurrl/chocolatey-pkgs/tree/master/epr)

    ```shell
    $ choco install epr
    ```

  - Via AUR

    Maintained by [jneidel](https://aur.archlinux.org/packages/epr-git/)

    ```shell
    $ yay -S epr-git
    ```

  - Manually

    Clone this repo, tweak `epr.py` as much as you see fit, rename it to `epr`, make it executable and put it somewhere in `PATH`.

## Match a book in an X11 window manager

If you use xterm, start a separate window for each book. The terminal sets
`WM_CLASS` when it creates the window.

```sh
book='/path/to/My Sample Book.epub'
xterm -name "${book##*/}" -class Epr -e epr "$book"
```

Run `xprop WM_CLASS` and click that window. The instance is
`My Sample Book.epub` and the class is `Epr`. Use the instance to match a
filename or the class to match all readers. Files with the same name in
different directories have the same instance. Quitting epr closes this
window. If you reuse an existing xterm, its instance stays the same.

## Checkout [`epy`](https://github.com/wustho/epy)!

It's just a fork of this `epr` with little more features:

- Formats supported: epub, epub3, fb2, mobi, azw3, url.
- Reading progress percentage
- Bookmarks
- External dictionary integration
- Table of contents scheme like regular ebook reader
- Inline formats: **bold** and _italic_ (depend on terminal and font capability. Italic only supported in python>=3.7)
- Text-to-Speech (with additional setup)
- Page flip animation
- Seamless between chapter

Install it with:

```shell
$ pip3 install git+https://github.com/wustho/epy
```

## Page turns

Page turns are instant by default. Set `EPR_SMOOTH_SCROLL=1` for a short
animation on single page turns within a chapter. Line scrolling and jumps
between chapters remain immediate.

To keep two lines of context, run `EPR_PAGE_OVERLAP=2 epr book.epub`.
An asterisk in the margin marks each repeated row after Page Up or Page
Down. The default is zero. Negative values and values at least as large
as the reading area are ignored. The End marker appears before moving
to the next chapter.

## XML support

If opening a book fails with a pyexpat error, run
`python3 -c 'import pyexpat; print(pyexpat.EXPAT_VERSION)'` using the Python
executable named in the error. If that also fails, repair the Python and
Expat installation using the same package manager. On macOS, check that
Homebrew Python loads a compatible Expat library. Reinstalling the book
will not fix a missing library symbol.

## Page margins

Press `M` to toggle one blank row above and below the text. Enter a count
before `M` to choose the number of rows on each side. For example, `3M`
sets three blank rows at the top and bottom, and `0M` clears them. Margins
start at zero and are saved with each book. If the terminal becomes too
short, epr temporarily reduces the margins to keep text visible.

## Quickly Read from History

Rather than invoking `epr /path/to/file` each time you are going to read, you might find it easier to do just `epr STRINGS.`

Example:

``` shell
$ epr dumas count mont
```

If `STRINGS` is not any file, `epr` will choose from reading history, best matched `path/to/file` with those `STRINGS.` So, the more `STRINGS` given the more accurate it will find.

Run `epr -r` to show list of all reading history.

You can read different books in separate windows. Each keeps its own
position. If you open the same book twice, the last save wins.

Only files still on disk appear in the list. epr keeps the positions for
missing downloads and recognizes a book by its EPUB member names, sizes and
checksums. Repacking a book with different timestamps or compression works.
Changed chapters or metadata count as a different edition. For an older
path-only history entry, open the book at its old path once before moving it.

## Reading position

Press `i` to show the current chapter and the visible line range at the bottom
of the page. In a narrow window, `2/5 L13/42` means chapter 2 of 5, starting at
line 13 of 42 in that chapter. If the numbers would be cut off, epr drops
the chapter total, then the chapter number, then the line total as needed.
The next key works as usual and clears the indicator. Line numbers reflect
the current text width.

## Opening an Image

Just hit `o` when `[IMG:n]` (_n_ is any number) comes up on a page. If there's only one of those, it will automatically open the image using viewer, but if there are more than one, cursor will appear to help you choose which image then press `RET` to open it and `q` to cancel.

Set `EPR_IMAGE_VIEWER` to choose a viewer just for epr. It takes an executable and
optional arguments. For example, to fit large images to the screen with feh:

```sh
EPR_IMAGE_VIEWER='feh --scale-down' epr book.epub
```

Quote paths or arguments containing spaces, as in `'"/opt/My Viewer/bin/view" --fit'`.
epr splits the command using shell-style quoting and appends the image path as
the last argument. It runs the viewer directly, so shell expansions and pipes
are unavailable. If the setting is empty, the quotes are unmatched, or the
executable cannot be found, epr uses its usual viewer detection.

In iTerm2, install [imgcat](https://iterm2.com/documentation-images.html)
and select it to preview images in the terminal:

```sh
EPR_IMAGE_VIEWER='imgcat --height 80%' epr book.epub
```

Press `o` on a page with an image, then press any key to dismiss the preview
and return to the same page. This also works with an absolute path to `imgcat`.

## Colorscheme

This is just a simple colorscheme involving foreground dan background color only, no syntax highlighting.
You can cycle color between default terminal color, dark or light respectively by pressing `c`.
You can also switch color to default, dark or light by pressing `0c`, `1c` or `2c` respectively.

Customizing dark/light colorscheme needs to be done inside the source code by editing these lines:

```python
# colorscheme
# DARK/LIGHT = (fg, bg)
# -1 is default terminal fg/bg
DARK = (252, 235)
LIGHT = (239, 223)
```

To see available values assigned to colors, you can run this one-liner on bash:

```shell
$ i=0; for j in {1..16}; do for k in {1..16}; do printf "\e[1;48;05;${i}m %03d \e[0m" $i; i=$((i+1)); done; echo; done
```

## Known Issues

1. Search function can't find occurrences that span across multiple lines

   Only capable of finding pattern that span inside a single line, not sentence.
   So works more effectively for finding word or letter rather than long phrase or sentence.

   As workarounds, You can increase text area width to increase its reach or dump
   the content of epub using `-d` option, which will dump each paragraph into a single line separated by empty line
   (or lines depending on the epub), to be later piped into `grep`, `rg` etc. Pretty useful to find book quotes.

   Example:

   ```shell
   # to get 1 paragraph before and after a paragraph containing "Overdue"
   $ epr -d the_girl_next_door.epub | grep Overdue -C 2
   ```

2. Some TOC issues (Checkout [`epy`](https://github.com/wustho/epy) if you're bothered with these issues):

   - "-" chapters in TOC

     This happens because not every chapter file (inside some epubs) is given navigation points.
     Some epubs even won't let you navigate between chapter, thus you'll find all chapters named as
     "-" using `epr` for these kind of epubs.

   - Skipped chapters in TOC

     Example:

     ```
     Table of Contents
     -----------------

         1. Title Page
         2. Chapter I
         3. Chapter V
     ```

     This happens because Chapter II to Chapter IV is probably in the same file with Chapter I,
     but in different sections, e. g. `ch000.html#section1` and `ch000.html#section2.`

     But don't worry, you should not miss any part to read. This just won't let you navigate
     to some points using TOC.

   - Sometimes page flipping itself to new chapter when scrolling

     This might be disorienting. To avoid this issue, you can use [`epy`](https://github.com/wustho/epy) instead
     which fixed this issue by setting its config `SeamlessBetweenChapters`.

## Inspirations

- https://github.com/aerkalov/ebooklib
- https://github.com/rupa/epub
