"""
title: Office Files — Create & Edit Word (.docx), Excel (.xlsx), and PowerPoint (.pptx)
author: Local AI Workspace
version: 1.1.0
description: Creates and edits real Excel (.xlsx), Word (.docx), and PowerPoint (.pptx) files on drive E: and returns clickable download links in chat.
"""

import io
import json
import os
from typing import Any, Optional

import docx
import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from pptx import Presentation
from pptx.util import Inches, Pt
from starlette.datastructures import Headers, UploadFile

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
PPTX_MIME = "application/vnd.openxmlformats-officedocument.presentationml.presentation"


def _safe_filename(name: str, default_base: str, ext: str) -> str:
    base = os.path.basename((name or "").strip()) or default_base
    root, cur_ext = os.path.splitext(base)
    if cur_ext.lower() != ext:
        base = f"{root or default_base}{ext}"
    return base


async def _save_to_open_webui(raw_bytes: bytes, filename: str, mime: str, request: Any, user_dict: dict) -> dict:
    from open_webui.models.users import UserModel
    from open_webui.routers.files import upload_file_handler

    user_obj = UserModel(**user_dict)
    up = UploadFile(
        io.BytesIO(raw_bytes),
        filename=filename,
        headers=Headers({"content-type": mime}),
    )
    saved = await upload_file_handler(
        request=request,
        file=up,
        metadata=None,
        process=False,
        process_in_background=False,
        user=user_obj,
    )
    fid = saved.id if hasattr(saved, "id") else saved["id"]
    url = f"/api/v1/files/{fid}/content"
    return {
        "file_id": fid,
        "filename": filename,
        "download_url": url,
        "markdown_link": f"[📥 Tải xuống {filename}]({url})",
        "instruction": f"Present this exact clickable Markdown link to the user: [📥 Tải xuống {filename}]({url})",
    }


async def _resolve_source_file(file_id: str, ext: str, user_dict: dict, chat_files: Optional[list]) -> tuple[str, str]:
    from open_webui.models.files import Files
    from open_webui.storage.provider import Storage

    candidates = []
    if file_id and file_id.strip():
        cid = file_id.strip()
        if "/files/" in cid:
            cid = cid.split("/files/", 1)[1].split("/", 1)[0]
        candidates.append(cid)

    for item in chat_files or []:
        if isinstance(item, dict):
            fid = item.get("id") or (item.get("file") or {}).get("id")
            if fid and fid not in candidates:
                candidates.append(fid)

    uid = user_dict.get("id")
    role = user_dict.get("role")

    for cid in candidates:
        f = await Files.get_file_by_id(cid)
        if not f:
            continue
        if role != "admin" and f.user_id != uid:
            continue
        orig_name = (f.meta or {}).get("name") or f.filename or ""
        if not file_id and not orig_name.lower().endswith(ext):
            continue
        local_path = Storage.get_file(f.path)
        return local_path, orig_name

    raise ValueError(f"No accessible {ext} file found. Attach a {ext} file to the chat or pass a valid file_id.")


def _style_worksheet(ws):
    if ws.max_row >= 1:
        hdr_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
        hdr_font = Font(bold=True, color="FFFFFF")
        for cell in ws[1]:
            if cell.value is not None:
                cell.fill = hdr_fill
                cell.font = hdr_font
                cell.alignment = Alignment(horizontal="center", vertical="center")
    for col_idx in range(1, ws.max_column + 1):
        col_letter = get_column_letter(col_idx)
        max_len = 10
        for row_idx in range(1, min(ws.max_row + 1, 200)):
            val = ws.cell(row=row_idx, column=col_idx).value
            if val is not None:
                max_len = max(max_len, min(len(str(val)) + 3, 50))
        ws.column_dimensions[col_letter].width = max_len


class Tools:
    def __init__(self):
        pass

    async def create_excel_file(
        self,
        filename: str,
        sheets_json: str,
        __request__: Any = None,
        __user__: Optional[dict] = None,
    ) -> str:
        """
        Create a new Excel (.xlsx) workbook and return a clickable download link.

        :param filename: Desired filename, e.g. 'bang_luong.xlsx'.
        :param sheets_json: JSON string defining sheets. Either a list of objects
            [{"name": "Sheet1", "headers": ["ColA", "ColB"], "rows": [["A", 10], ["B", 20]], "formulas": [{"cell": "B4", "formula": "=SUM(B2:B3)"}]}]
            OR a dict {"Sheet1": [["ColA", "ColB"], ["A", 10]]}.
        """
        if not __request__ or not __user__:
            return json.dumps({"error": "Missing request/user context"})

        safe_name = _safe_filename(filename, "workbook", ".xlsx")
        data = json.loads(sheets_json) if isinstance(sheets_json, str) else sheets_json

        wb = openpyxl.Workbook()
        wb.remove(wb.active)

        if isinstance(data, dict):
            sheets = [{"name": k, "rows": v} for k, v in data.items()]
        elif isinstance(data, list):
            sheets = data
        else:
            raise ValueError("sheets_json must be a JSON list of sheet objects or a dict of {sheet_name: rows}.")

        if not sheets:
            sheets = [{"name": "Sheet1", "rows": []}]

        for idx, sh in enumerate(sheets, 1):
            ws = wb.create_sheet(title=str(sh.get("name") or f"Sheet{idx}")[:31])
            headers = sh.get("headers") or []
            if headers:
                ws.append(list(headers))
            for r in sh.get("rows") or []:
                ws.append(list(r))
            for fm in sh.get("formulas") or []:
                if fm.get("cell") and fm.get("formula"):
                    ws[fm["cell"]] = fm["formula"]
            _style_worksheet(ws)

        buf = io.BytesIO()
        wb.save(buf)
        res = await _save_to_open_webui(buf.getvalue(), safe_name, XLSX_MIME, __request__, __user__)
        res["sheets_created"] = wb.sheetnames
        return json.dumps(res, ensure_ascii=False)

    async def edit_excel_file(
        self,
        operations_json: str,
        file_id: str = "",
        output_filename: str = "",
        __request__: Any = None,
        __user__: Optional[dict] = None,
        __files__: Optional[list] = None,
    ) -> str:
        """
        Edit an attached or existing Excel (.xlsx) workbook and return a download link for the modified file.

        :param operations_json: JSON object with any of:
            {
              "set_cells": [{"sheet": "Sheet1", "cell": "B2", "value": 50000}],
              "append_rows": [{"sheet": "Sheet1", "rows": [["New Item", 12000]]}],
              "delete_rows": [{"sheet": "Sheet1", "start_row": 3, "count": 1}],
              "add_sheets": [{"name": "Summary", "headers": ["Metric", "Value"], "rows": [["Total", "=SUM(Sheet1!B2:B10)"]]}],
              "replace_text": [{"find": "old", "replace": "new"}]
            }
        :param file_id: Optional file_id of the source .xlsx (leave empty to auto-use the .xlsx attached in chat).
        :param output_filename: Optional output filename (defaults to '<original>_edited.xlsx').
        """
        if not __request__ or not __user__:
            return json.dumps({"error": "Missing request/user context"})

        src_path, orig_name = await _resolve_source_file(file_id, ".xlsx", __user__, __files__)
        ops = json.loads(operations_json) if isinstance(operations_json, str) else operations_json
        wb = openpyxl.load_workbook(src_path)

        def _get_ws(name: Optional[str]):
            if name and name in wb.sheetnames:
                return wb[name]
            return wb.active

        changes = 0
        for item in ops.get("set_cells") or []:
            ws = _get_ws(item.get("sheet"))
            ws[item["cell"]] = item.get("value")
            changes += 1

        for item in ops.get("append_rows") or []:
            ws = _get_ws(item.get("sheet"))
            for r in item.get("rows") or []:
                ws.append(list(r))
                changes += 1

        for item in ops.get("delete_rows") or []:
            ws = _get_ws(item.get("sheet"))
            ws.delete_rows(int(item["start_row"]), int(item.get("count", 1)))
            changes += 1

        for sh in ops.get("add_sheets") or []:
            title = str(sh.get("name") or "NewSheet")[:31]
            ws = wb[title] if title in wb.sheetnames else wb.create_sheet(title=title)
            if sh.get("headers"):
                ws.append(list(sh["headers"]))
            for r in sh.get("rows") or []:
                ws.append(list(r))
            _style_worksheet(ws)
            changes += 1

        for rep in ops.get("replace_text") or []:
            find_s = str(rep.get("find", ""))
            repl_s = str(rep.get("replace", ""))
            if find_s:
                for ws in wb.worksheets:
                    for row in ws.iter_rows():
                        for cell in row:
                            if isinstance(cell.value, str) and find_s in cell.value:
                                cell.value = cell.value.replace(find_s, repl_s)
                                changes += 1

        default_out = f"{os.path.splitext(orig_name)[0]}_edited.xlsx"
        safe_name = _safe_filename(output_filename, os.path.splitext(default_out)[0], ".xlsx")
        buf = io.BytesIO()
        wb.save(buf)
        res = await _save_to_open_webui(buf.getvalue(), safe_name, XLSX_MIME, __request__, __user__)
        res["changes_applied"] = changes
        return json.dumps(res, ensure_ascii=False)

    async def create_word_file(
        self,
        filename: str,
        title: str,
        sections_json: str,
        __request__: Any = None,
        __user__: Optional[dict] = None,
    ) -> str:
        """
        Create a new Word (.docx) document with headings, paragraphs, bullets, and tables, returning a download link.

        :param filename: Desired filename, e.g. 'bao_cao.docx'.
        :param title: Main document title (level 0 heading).
        :param sections_json: JSON list of sections:
            [{"heading": "1. Overview", "level": 1, "paragraphs": ["Text..."], "bullets": ["Item 1"], "table": [["Col1", "Col2"], ["Val1", "Val2"]]}]
        """
        if not __request__ or not __user__:
            return json.dumps({"error": "Missing request/user context"})

        safe_name = _safe_filename(filename, "document", ".docx")
        sections = json.loads(sections_json) if isinstance(sections_json, str) else sections_json

        doc = docx.Document()
        if title:
            doc.add_heading(str(title), level=0)

        for sec in sections or []:
            if sec.get("heading"):
                doc.add_heading(str(sec["heading"]), level=int(sec.get("level", 1)))
            for p in sec.get("paragraphs") or []:
                doc.add_paragraph(str(p))
            for b in sec.get("bullets") or []:
                doc.add_paragraph(str(b), style="List Bullet")
            tbl_rows = sec.get("table") or []
            if tbl_rows:
                cols = max(len(r) for r in tbl_rows)
                tbl = doc.add_table(rows=len(tbl_rows), cols=cols)
                tbl.style = "Table Grid"
                for r_idx, row in enumerate(tbl_rows):
                    for c_idx, val in enumerate(row):
                        tbl.cell(r_idx, c_idx).text = str(val)

        buf = io.BytesIO()
        doc.save(buf)
        res = await _save_to_open_webui(buf.getvalue(), safe_name, DOCX_MIME, __request__, __user__)
        return json.dumps(res, ensure_ascii=False)

    async def edit_word_file(
        self,
        operations_json: str,
        file_id: str = "",
        output_filename: str = "",
        __request__: Any = None,
        __user__: Optional[dict] = None,
        __files__: Optional[list] = None,
    ) -> str:
        """
        Edit an attached or existing Word (.docx) document and return a download link for the updated file.

        :param operations_json: JSON object with any of:
            {
              "replace_text": [{"find": "old text", "replace": "new text"}],
              "update_table_cells": [{"table_index": 0, "row": 1, "col": 1, "value": "Updated"}],
              "append_sections": [{"heading": "Appendix", "level": 1, "paragraphs": ["Added paragraph"], "bullets": ["Note 1"], "table": [["A", "B"], ["1", "2"]]}]
            }
        :param file_id: Optional file_id of the source .docx (leave empty to auto-use the .docx attached in chat).
        :param output_filename: Optional output filename (defaults to '<original>_edited.docx').
        """
        if not __request__ or not __user__:
            return json.dumps({"error": "Missing request/user context"})

        src_path, orig_name = await _resolve_source_file(file_id, ".docx", __user__, __files__)
        ops = json.loads(operations_json) if isinstance(operations_json, str) else operations_json
        doc = docx.Document(src_path)
        changes = 0

        for rep in ops.get("replace_text") or []:
            find_s = str(rep.get("find", ""))
            repl_s = str(rep.get("replace", ""))
            if not find_s:
                continue
            for p in doc.paragraphs:
                if find_s in p.text:
                    p.text = p.text.replace(find_s, repl_s)
                    changes += 1
            for tbl in doc.tables:
                for row in tbl.rows:
                    for cell in row.cells:
                        for p in cell.paragraphs:
                            if find_s in p.text:
                                p.text = p.text.replace(find_s, repl_s)
                                changes += 1

        for upd in ops.get("update_table_cells") or []:
            t_idx = int(upd.get("table_index", 0))
            if 0 <= t_idx < len(doc.tables):
                doc.tables[t_idx].cell(int(upd["row"]), int(upd["col"])).text = str(upd.get("value", ""))
                changes += 1

        for sec in ops.get("append_sections") or []:
            if sec.get("heading"):
                doc.add_heading(str(sec["heading"]), level=int(sec.get("level", 1)))
                changes += 1
            for p in sec.get("paragraphs") or []:
                doc.add_paragraph(str(p))
                changes += 1
            for b in sec.get("bullets") or []:
                doc.add_paragraph(str(b), style="List Bullet")
                changes += 1
            tbl_rows = sec.get("table") or []
            if tbl_rows:
                cols = max(len(r) for r in tbl_rows)
                tbl = doc.add_table(rows=len(tbl_rows), cols=cols)
                tbl.style = "Table Grid"
                for r_idx, row in enumerate(tbl_rows):
                    for c_idx, val in enumerate(row):
                        tbl.cell(r_idx, c_idx).text = str(val)
                changes += 1

        default_out = f"{os.path.splitext(orig_name)[0]}_edited.docx"
        safe_name = _safe_filename(output_filename, os.path.splitext(default_out)[0], ".docx")
        buf = io.BytesIO()
        doc.save(buf)
        res = await _save_to_open_webui(buf.getvalue(), safe_name, DOCX_MIME, __request__, __user__)
        res["changes_applied"] = changes
        return json.dumps(res, ensure_ascii=False)

    async def create_powerpoint_file(
        self,
        filename: str,
        slides_json: str,
        __request__: Any = None,
        __user__: Optional[dict] = None,
    ) -> str:
        """
        Create a new PowerPoint (.pptx) presentation and return a clickable download link.

        :param filename: Desired filename, e.g. 'thuyet_trinh.pptx'.
        :param slides_json: JSON list of slides:
            [
              {"title": "Main Deck Title", "subtitle": "Subtitle or Author"},
              {"title": "Agenda", "bullets": ["Point 1", "Point 2"]},
              {"title": "Metrics", "table": [["Metric", "Value"], ["Speed", "100 tok/s"]]}
            ]
        """
        if not __request__ or not __user__:
            return json.dumps({"error": "Missing request/user context"})

        safe_name = _safe_filename(filename, "presentation", ".pptx")
        slides = json.loads(slides_json) if isinstance(slides_json, str) else slides_json
        if not isinstance(slides, list) or not slides:
            raise ValueError("slides_json must be a non-empty JSON list of slide objects.")

        prs = Presentation()
        prs.slide_width = Inches(13.333)
        prs.slide_height = Inches(7.5)

        for idx, s in enumerate(slides):
            title_txt = str(s.get("title") or f"Slide {idx + 1}")
            subtitle_txt = s.get("subtitle")
            bullets = s.get("bullets") or []
            tbl_rows = s.get("table") or []

            if idx == 0 and subtitle_txt and not bullets and not tbl_rows:
                slide = prs.slides.add_slide(prs.slide_layouts[0])
                slide.shapes.title.text = title_txt
                if len(slide.placeholders) > 1:
                    slide.placeholders[1].text = str(subtitle_txt)
            elif tbl_rows and not bullets:
                slide = prs.slides.add_slide(prs.slide_layouts[5])
                slide.shapes.title.text = title_txt
                rows_n = len(tbl_rows)
                cols_n = max(len(r) for r in tbl_rows)
                tbl_shape = slide.shapes.add_table(
                    rows_n, cols_n, Inches(0.8), Inches(1.8), Inches(11.7), Inches(min(4.8, 0.7 * rows_n))
                )
                tbl = tbl_shape.table
                for r_i, row in enumerate(tbl_rows):
                    for c_i, val in enumerate(row):
                        cell = tbl.cell(r_i, c_i)
                        cell.text = str(val)
                        for p in cell.text_frame.paragraphs:
                            p.font.size = Pt(16)
                            if r_i == 0:
                                p.font.bold = True
            else:
                slide = prs.slides.add_slide(prs.slide_layouts[1])
                slide.shapes.title.text = title_txt
                tf = slide.placeholders[1].text_frame
                tf.clear()
                items = list(bullets) if bullets else ([str(subtitle_txt)] if subtitle_txt else [])
                for b_i, b in enumerate(items):
                    p = tf.paragraphs[0] if b_i == 0 else tf.add_paragraph()
                    p.text = str(b)
                    p.level = 0
                    p.font.size = Pt(20)

        buf = io.BytesIO()
        prs.save(buf)
        res = await _save_to_open_webui(buf.getvalue(), safe_name, PPTX_MIME, __request__, __user__)
        res["slides_created"] = len(prs.slides)
        return json.dumps(res, ensure_ascii=False)
