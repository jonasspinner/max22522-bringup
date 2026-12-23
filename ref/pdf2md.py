#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Convert the downloaded PDF files to Markdown.

Writes <name>/<name>.md and the figures in <name>/img/ for each <name>/<name>.pdf.

pymupdf4llm converts text, headings and figures. Its tables are replaced: it
distributes text to the wrong cells where cells are merged, which register maps
do all the time. Here, tables are built from the lines drawn in the PDF, which
pdfplumber finds. They are written as HTML if they have merged cells, which Markdown
tables cannot express. Tables without lines are kept, with a picture of the original.

Every page is compared with the text stored in the PDF, and words that are missing
in the Markdown are reported.

Needs: pip install pymupdf4llm pdfplumber
"""

import argparse
import html
import os
import re
import statistics
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

# Several processes run in parallel, so keep each of them on few threads. Has to
# be set before the import.
os.environ.setdefault("OMP_NUM_THREADS", "2")

import pdfplumber
import pymupdf
import pymupdf4llm
from pdfplumber.table import Table

PAGES_PER_JOB = 5

Box = tuple[float, float, float, float]  # x0, y0, x1, y1
Word = tuple  # x0, y0, x1, y1, text, ... as returned by pymupdf


def lines_of(words: list[Word]) -> list[str]:
    """Join words, given in the order of the PDF, to lines."""
    lines: list[list[str]] = []
    last = None
    for w in words:
        middle = (w[1] + w[3]) / 2
        # Subscripts are only shifted a bit, so they stay on the line
        if last is None or not (last[1] < middle < last[3]) and w[0] < last[2]:
            lines.append([])
        lines[-1].append(w[4])
        last = w
    return [" ".join(line) for line in lines]


def inside(word: Word, box: Box) -> bool:
    x, y = (word[0] + word[2]) / 2, (word[1] + word[3]) / 2
    return box[0] <= x < box[2] and box[1] <= y < box[3]


def split_min_typ_max(rows: list[list[Box]], words: list[Word]) -> list[list[Box]]:
    """Split cells below MIN, TYP, MAX, which have no lines in between."""
    result = []
    borders = None
    for row in rows:
        new = []
        for cell in row:
            content = [w for w in words if inside(w, cell)]
            if [w[4] for w in content] == ["MIN", "TYP", "MAX"]:
                mid = [(a[2] + b[0]) / 2 for a, b in zip(content, content[1:])]
                borders = (cell[0], *mid, cell[2])
            if borders and abs(cell[0] - borders[0]) < 2 and abs(cell[2] - borders[-1]) < 2:
                new += [(a, cell[1], b, cell[3]) for a, b in zip(borders, borders[1:])]
            else:
                new.append(cell)
        result.append(new)
    return result


def table_to_md(table: Table, words: list[Word]) -> str:
    rows = [[c for c in row.cells if c] for row in table.rows]
    rows = split_min_typ_max([r for r in rows if r], words)

    # Tables that touch each other are found as one, split them at empty rows
    # and where a new header starts
    parts: list[list] = [[]]
    for row in rows:
        text = ["<br>".join(html.escape(t, quote=False)
                            for t in lines_of([w for w in words if inside(w, c)]))
                for c in row]
        if len(row) == 1 and not text[0]:
            parts.append([])
            continue
        if text[0] in ("BIT", "BITFIELD") and parts[-1]:
            parts.append([])
        parts[-1].append((row, text))
    return "\n\n".join(part_to_md(p) for p in parts if p)


def part_to_md(rows: list[tuple[list[Box], list[str]]]) -> str:
    def grid(values) -> list[float]:
        result: list[float] = []
        for v in sorted(values):
            if not result or v - result[-1] > 2:
                result.append(v)
        return result

    def index(borders: list[float], value: float) -> int:
        return min(range(len(borders)), key=lambda i: abs(borders[i] - value))

    xs = grid(x for row, _ in rows for c in row for x in (c[0], c[2]))
    ys = grid(y for row, _ in rows for c in row for y in (c[1], c[3]))
    cells: list[list[tuple[str, int, int]]] = []
    for row, text in rows:
        cells.append([])
        for c, t in zip(row, text):
            colspan = index(xs, c[2]) - index(xs, c[0])
            rowspan = index(ys, c[3]) - index(ys, c[1])
            cells[-1].append((t, colspan, rowspan))

    if all(cs == rs == 1 for row in cells for _, cs, rs in row) and len(
        {len(row) for row in cells}
    ) == 1:
        lines = ["|" + "|".join(t.replace("|", "\\|") for t, _, _ in row) + "|" for row in cells]
        lines.insert(1, "|" + "---|" * len(cells[0]))
        return "\n".join(lines)

    out = ["<table>"]
    for i, line in enumerate(cells):
        tag = "td" if i else "th"
        out.append("<tr>" + "".join(
            f"<{tag}"
            + (f' colspan="{cs}"' if cs > 1 else "")
            + (f' rowspan="{rs}"' if rs > 1 else "")
            + f">{t}</{tag}>"
            for t, cs, rs in line) + "</tr>")
    out.append("</table>")
    return "\n".join(out)


def region_to_md(box: Box, tables: list[Table], words: list[Word], notes: list[str]) -> str:
    """Convert everything in a region: its tables and the text between them."""
    parts = [(t.bbox[1], table_to_md(t, words)) for t in tables]
    rest = [w for w in words if inside(w, box) and not any(inside(w, t.bbox) for t in tables)]
    parts += [(w[1], w[4]) for w in rest]
    if len(rest) > 5:
        notes.append(f"{len(rest)} words next to a table, please check")
    parts.sort(key=lambda p: p[0])
    out = ""
    previous_table = True
    for _, text in parts:
        is_table = text.startswith(("|", "<table>"))
        out += ("\n\n" if is_table or previous_table else " ") + text
        previous_table = is_table
    return out + "\n\n"


def code_to_md(box: Box, words: list[Word]) -> str:
    """Rebuild a listing, with the indentation from the position on the page."""
    content = [w for w in words if inside(w, box)]
    width = statistics.median((w[2] - w[0]) / len(w[4]) for w in content)
    left = min(w[0] for w in content)
    rows: list[tuple[float, list[Word]]] = []
    for w in sorted(content, key=lambda w: (w[1] + w[3]) / 2):
        if not rows or (w[1] + w[3]) / 2 - rows[-1][0] > 3:
            rows.append(((w[1] + w[3]) / 2, []))
        rows[-1][1].append(w)
    out = []
    for _, row in rows:
        line = ""
        end = None
        for w in sorted(row):
            if end is None:
                line = " " * round((w[0] - left) / width)
            elif w[0] - end > width / 4:
                line += " " * max(1, round((w[0] - end) / width))
            line += w[4]
            end = w[2]
        out.append(line)
    return "\n\n```c\n" + "\n".join(out) + "\n```\n\n"


def is_code_line(box: dict) -> bool:
    return box["class"] == "picture" and box["bbox"][3] - box["bbox"][1] < 14


def find_tables(plumber_page: pdfplumber.page.Page) -> list[Table]:
    """Return all grids with more than one cell that are not part of another one."""
    tables = [t for t in plumber_page.find_tables() if len(t.cells) > 1]
    return [t for t in tables if not any(
        t is not o and pymupdf.Rect(t.bbox) in pymupdf.Rect(o.bbox) for o in tables)]


def fix_page(
    page: pymupdf.Page, plumber_page: pdfplumber.page.Page, chunk: dict, images: str
) -> tuple[str, list[str]]:
    """Replace tables and listings in the output of pymupdf4llm."""
    text = chunk["text"]
    words = page.get_text("words", sort=False)
    tables = find_tables(plumber_page)
    boxes = chunk["page_boxes"]
    notes: list[str] = []
    replacements = []

    def replace(box: dict, found: list[Table]) -> None:
        for t in found:
            tables.remove(t)
        replacements.append((box["pos"], region_to_md(box["bbox"], found, words, notes)))

    def add_picture(box: dict, dpi: int) -> None:
        image = f"{images}-table-{page.number + 1:04}-{box['index']:02}.png"
        page.get_pixmap(clip=box["bbox"], dpi=dpi).save(image)
        replacements.append(((box["pos"][0],) * 2, f"\n\n![]({image})\n\n"))

    for box in boxes:
        found = [t for t in tables if pymupdf.Rect(t.bbox).intersects(box["bbox"])]
        if box["class"] == "table" and found:
            replace(box, found)
        elif box["class"] == "table":
            add_picture(box, 150)
            notes.append("table without lines, compare with the picture")
        elif box["class"] == "picture" and found:
            # Some tables are taken for pictures. In a table all words are in the
            # grid, while diagrams have labels around it.
            content = [w for w in words if inside(w, box["bbox"])]
            in_grid = [w for w in content if any(inside(w, t.bbox) for t in found)]
            if content and len(in_grid) > 0.9 * len(content):
                if any(len(t.cells) > 1000 for t in found):
                    add_picture(box, 400)
                    notes.append("very large table, compare with the picture")
                replace(box, found)
            else:
                for t in found:
                    tables.remove(t)

    # The rest of a table at the top of a page can be taken for normal text
    for t in tables[:]:
        parts = [b for b in boxes if inside((*b["bbox"], ""), t.bbox)]
        if parts:
            for box in parts[1:]:
                replacements.append((box["pos"], ""))
            box = {"pos": parts[0]["pos"], "bbox": t.bbox}
            replace(box, [t])
        else:
            notes.append("grid not converted")

    i = 0
    while i < len(boxes):
        j = i
        while j < len(boxes) and is_code_line(boxes[j]):
            j += 1
        if j - i >= 3:
            area = pymupdf.Rect(boxes[i]["bbox"])
            for box in boxes[i:j]:
                area |= pymupdf.Rect(box["bbox"])
            area += (-1, -1, 1, 1)
            replacements.append(((boxes[i]["pos"][0], boxes[j - 1]["pos"][1]),
                                 code_to_md(area, words)))
        i = max(j, i + 1)

    for (start, stop), new in sorted(replacements, reverse=True):
        text = text[:start] + new + text[stop:]
    return text, notes


def missing_words(page: pymupdf.Page, md: str) -> Counter[str]:
    def split(text: str) -> Counter[str]:
        return Counter(re.findall(r"[^\W_]+", text))

    plain = re.sub(r"<br>|<!--.*?-->|</?(table|tr|t[hd])[^>]*>|!\[\]\([^)]*\)", " ", md)
    plain = html.unescape(re.sub(r"</?(su[bp]|u|s|b|i|mark)>|[*`~\\]", "", plain))
    return split(page.get_text()) - split(plain)


def convert(pdf: Path, pages: list[int]) -> list[tuple]:
    """Return (page number, Markdown, missing words, words in PDF, notes) per page."""
    os.chdir(pdf.parent)  # keeps the image links relative
    chunks = pymupdf4llm.to_markdown(
        pdf.name,
        pages=pages,
        page_chunks=True,
        write_images=True,
        image_path="img",
        dpi=150,
    )
    result = []
    with pymupdf.open(pdf.name) as doc, pdfplumber.open(pdf.name) as plumber:
        for number, chunk in zip(pages, chunks, strict=True):
            page = doc[number]
            md, notes = fix_page(page, plumber.pages[number], chunk, f"img/{pdf.stem}")
            total = len(re.findall(r"[^\W_]+", page.get_text()))
            result.append((number + 1, md, missing_words(page, md), total, notes))
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("pdf", nargs="*", type=Path, help="default: all downloaded files")
    parser.add_argument("-j", "--jobs", type=int, default=max(1, (os.cpu_count() or 2) // 2))
    args = parser.parse_args()

    pdfs = args.pdf or sorted(Path(__file__).parent.glob("*/*.pdf"))
    if not pdfs:
        sys.exit("No PDF files, run download.sh first")

    with ProcessPoolExecutor(args.jobs) as pool:
        jobs = {}
        for pdf in (p.resolve() for p in pdfs):
            (pdf.parent / "img").mkdir(exist_ok=True)
            with pymupdf.open(pdf) as doc:
                pages = list(range(len(doc)))
            jobs[pdf] = [
                pool.submit(convert, pdf, pages[i : i + PAGES_PER_JOB])
                for i in range(0, len(pages), PAGES_PER_JOB)
            ]
        for pdf, futures in jobs.items():
            result = [page for future in futures for page in future.result()]
            text = "\n\n".join(f"<!-- page {p[0]} -->\n\n{p[1].strip()}" for p in result)
            pdf.with_suffix(".md").write_text(text + "\n", encoding="utf-8")
            print(f"{pdf.stem}.md: {len(result)} pages, {sum(p[2].total() for p in result)} "
                  f"of {sum(p[3] for p in result)} words not found")
            for number, _, missing, _, notes in result:
                if missing:
                    notes = [*notes, "not found: " + " ".join(missing)[:150]]
                if notes:
                    print(f"  page {number}: {'; '.join(notes)}")


if __name__ == "__main__":
    main()
