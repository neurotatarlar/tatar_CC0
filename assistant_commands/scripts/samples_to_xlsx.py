#!/usr/bin/env python3
"""Put review samples into the reviewers' Excel form (reference/review_template.xlsx), one tab per sample.

Usage: python3 scripts/samples_to_xlsx.py out/corpus_100k [--out out/corpus_100k_samples.xlsx]
The template has instructions in rows 1-6, headers in row 7 and sentences from row 8 (column A), with an
OK/A/B/C/D drop-down in column B and a percentage summary in E2:E6. The drop-down and the formulas are
stretched to the sample size. A "key" tab maps every row back to its topic, intent, style and template.
"""
import argparse, csv, re
from copy import copy
from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Font
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parent.parent
FIRST = 8


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("--out")
    ap.add_argument("--template", default=str(ROOT / "reference/review_template.xlsx"))
    a = ap.parse_args()
    base = ROOT / a.name
    out = Path(a.out) if a.out else base.parent / (base.name + "_samples.xlsx")
    wb = load_workbook(a.template)
    tpl = wb.worksheets[0]
    files = sorted(base.parent.glob(base.name + ".sample_*.csv"))
    key = wb.create_sheet("key")
    key.append(["tab", "row", "id", "topic", "intent", "style", "template_id", "template"])
    for c in key[1]:
        c.font = Font(bold=True)
    for f in files:
        rows = list(csv.DictReader(open(f, encoding="utf-8")))
        ws = wb.copy_worksheet(tpl)
        ws.title = "sample_" + f.stem.rsplit("_", 1)[1]
        for col in "ABCDEFGH":                                   # keep the template's column widths
            if col in tpl.column_dimensions:
                ws.column_dimensions[col].width = tpl.column_dimensions[col].width
        style = [copy(tpl.cell(FIRST, c)._style) for c in (1, 2, 3)]
        if ws.max_row >= FIRST:
            ws.delete_rows(FIRST, ws.max_row - FIRST + 1)
        last = FIRST + len(rows) - 1
        for i, r in enumerate(rows):
            for c, val in ((1, r["text"]), (2, None), (3, None)):
                cell = ws.cell(FIRST + i, c, val)
                cell._style = copy(style[c - 1])
            key.append([ws.title, FIRST + i, r["id"], r["topic"], r["intent"], r["style"], r["template_id"], r["template"]])
        for row in range(2, 7):                                  # =countif($B$8:$B$107,"OK")/100 -> sample range
            cell = ws.cell(row, 5)
            if isinstance(cell.value, str) and cell.value.startswith("="):
                v = re.sub(r"\$B\$\d+:\$B\$\d+", f"$B${FIRST}:$B${last}", cell.value)
                cell.value = re.sub(r"/\s*\d+\s*$", f"/{len(rows)}", v)
        ws.data_validations.dataValidation = []
        dv = DataValidation(type="list", formula1='"OK,A,B,C,D"', allow_blank=True)
        dv.add(f"B{FIRST}:B{last}")
        ws.add_data_validation(dv)
        print(f"{ws.title}: {len(rows)} sentences (rows {FIRST}-{last})")
    wb.remove(tpl)
    wb.move_sheet("key", offset=len(wb.sheetnames))
    for c, w in zip("ABCDEFGH", (10, 6, 14, 24, 22, 11, 28, 80)):
        key.column_dimensions[c].width = w
    wb.save(out)
    print(f"-> {out}")


if __name__ == "__main__":
    main()
