"""The parts lists of a project (bom.csv of each module) as one Excel file: a sheet with every part, then a sheet for each module."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

COLUMNS = (("id", "ID", "번호", 8), ("name", "Name", "이름", 26), ("source", "Make or buy", "제작 또는 구매", 13), ("function", "What it does", "하는 일", 46),
           ("maker", "Maker", "제조사", 18), ("part_number", "Part number", "품번", 22), ("product", "Product", "제품", 26), ("method", "How it is made", "만드는 방법", 30),
           ("url", "Link", "링크", 34), ("terms", "Terms of the file", "파일 이용 조건", 16), ("requirements", "Requirements", "요구 사항", 18),
           ("reason", "Why", "이유", 60), ("reference", "Reference", "참고", 24))
SOURCE = {"make": "제작", "buy": "구매", "purchased": "구매", "existing": "보유"}
HEAD = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
MAIN = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
PACK = "http://schemas.openxmlformats.org/package/2006"
STYLES = (HEAD + f'<styleSheet {MAIN}><fonts count="2"><font><sz val="10"/><name val="Malgun Gothic"/></font><font><b/><sz val="10"/><color rgb="FFFFFFFF"/>'
          '<name val="Malgun Gothic"/></font></fonts><fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
          '<fill><patternFill patternType="solid"><fgColor rgb="FF2563EB"/></patternFill></fill></fills><borders count="1"><border/></borders>'
          '<cellStyleXfs count="1"><xf/></cellStyleXfs><cellXfs count="2"><xf fontId="0" applyFont="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
          '<xf fontId="1" fillId="2" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center"/></xf></cellXfs></styleSheet>')


def letter(n: int) -> str:
    return chr(65 + n) if n < 26 else chr(64 + n // 26) + chr(65 + n % 26)


def sheet(rows: list, widths: list) -> str:
    def cell(r: int, c: int, v) -> str:
        text = "".join(ch for ch in str(v or "") if ch >= " " or ch in "\n\t")[:32000]
        return f'<c r="{letter(c)}{r}" t="inlineStr" s="{int(r == 1)}"><is><t xml:space="preserve">{escape(text)}</t></is></c>' if text else ""

    body = "".join(f'<row r="{i}">{"".join(cell(i, c, v) for c, v in enumerate(row))}</row>' for i, row in enumerate(rows, 1))
    cols = "".join(f'<col min="{i}" max="{i}" width="{w}" customWidth="1"/>' for i, w in enumerate(widths, 1))
    return (HEAD + f'<worksheet {MAIN}><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView>'
            f'</sheetViews><cols>{cols}</cols><sheetData>{body}</sheetData><autoFilter ref="A1:{letter(len(widths) - 1)}{len(rows)}"/></worksheet>')


def book(sheets: list) -> bytes:
    names = [escape(n, {'"': "&quot;"}) for n, _, _ in sheets]
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", HEAD + f'<Types xmlns="{PACK}/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
                             for i in range(1, len(sheets) + 1)) + "</Types>")
        z.writestr("_rels/.rels", HEAD + f'<Relationships xmlns="{PACK}/relationships"><Relationship Id="rId1" Type="{REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", HEAD + f'<workbook {MAIN} xmlns:r="{REL}"><sheets>'
                   + "".join(f'<sheet name="{n}" sheetId="{i}" r:id="rId{i}"/>' for i, n in enumerate(names, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", HEAD + f'<Relationships xmlns="{PACK}/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="{REL}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in range(1, len(sheets) + 1))
                   + f'<Relationship Id="rId{len(sheets) + 1}" Type="{REL}/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", STYLES)
        for i, (_, rows, widths) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", sheet(rows, widths))
    return out.getvalue()


def xlsx(root: Path, module: str | None = None, ko: bool = False) -> bytes:
    """The parts lists of every module of the project, or of one."""
    lists = []
    for m in json.loads((root / "project.json").read_text(encoding="utf-8")).get("modules") or []:
        rel = (m.get("cad") or {}).get("bom")
        path = (root / rel).resolve() if rel else None
        if not path or not path.is_relative_to(root.resolve()) or not path.is_file() or module not in (None, m["id"]):
            continue
        with open(path, encoding="utf-8-sig", newline="") as f:
            lists.append((m, list(csv.DictReader(f))))
    if not lists:
        raise ValueError("no parts list yet: the CAD is not made")
    used = [c for c in COLUMNS if any(r.get(c[0]) for _, rows in lists for r in rows)]
    known = {c[0] for c in COLUMNS}
    more = list(dict.fromkeys(k for _, rows in lists for r in rows for k in r if k and k not in known))
    head, widths = [c[2 if ko else 1] for c in used] + more, [c[3] for c in used] + [20] * len(more)
    say = lambda k, v: SOURCE.get(v, v) if ko and k == "source" else v
    line = lambda r: [say(c[0], r.get(c[0])) for c in used] + [r.get(k) for k in more]
    each = [((m["id"] + " " + str(m.get("name") or "")).replace("_", " ")[:31], [head] + [line(r) for r in rows], widths) for m, rows in lists]
    if len(each) == 1:
        return book(each)
    every = [["모듈" if ko else "Module"] + head] + [[m["id"]] + line(r) for m, rows in lists for r in rows]
    return book([("전체" if ko else "All parts", every, [9] + widths)] + each)
