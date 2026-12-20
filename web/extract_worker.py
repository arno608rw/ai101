import base64
import io
import json
import os
import sys
import xml.etree.ElementTree as ET
import zipfile

MAX_RAW_BYTES = 15 * 1024 * 1024
MAX_DOC_CHARS = 60000
MAX_IMAGE_SIDE = 1600
MAX_IMAGE_PIXELS = 25_000_000
MAX_ZIP_ENTRIES = 500
MAX_ZIP_UNCOMPRESSED = 50 * 1024 * 1024
MAX_XML_BYTES = 15 * 1024 * 1024
MAX_PDF_PAGES = 50

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
TEXT_EXTS = {
    ".txt", ".md", ".csv", ".tsv", ".json", ".xml", ".sql",
    ".ts", ".tsx", ".js", ".jsx", ".py", ".html", ".htm", ".css",
    ".log", ".yaml", ".yml", ".ini", ".ps1", ".env", ".toml",
}


def check_zip_safe(raw: bytes) -> None:
    with zipfile.ZipFile(io.BytesIO(raw)) as zf:
        infos = zf.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise ValueError(f"ไฟล์ ZIP มีรายการมากเกินไป ({len(infos)} > {MAX_ZIP_ENTRIES})")
        total = sum(max(0, i.file_size) for i in infos)
        if total > MAX_ZIP_UNCOMPRESSED:
            raise ValueError("ขนาดข้อมูลหลังแตกไฟล์ใหญ่เกินกำหนด (ป้องกัน ZIP Bomb)")


def extract_upload(filename: str, mime: str, raw: bytes) -> dict:
    if len(raw) > MAX_RAW_BYTES:
        raise ValueError(f"ขนาดไฟล์เกิน {MAX_RAW_BYTES // (1024 * 1024)} MB")

    ext = os.path.splitext(filename or "")[1].lower()
    mime_l = (mime or "").lower()

    # Images -> decompression-bomb guarded Pillow normalize in memory
    if ext in IMAGE_EXTS or (mime_l.startswith("image/") and ext not in {".svg", ".exe", ".dll", ".bat", ".cmd"}):
        from PIL import Image, ImageOps

        Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
        img = Image.open(io.BytesIO(raw))
        img = ImageOps.exif_transpose(img)
        if img.mode not in ("RGB", "L"):
            if "A" in img.mode:
                bg = Image.new("RGB", img.size, (255, 255, 255))
                rgba = img.convert("RGBA")
                bg.paste(rgba, mask=rgba.split()[3])
                img = bg
            else:
                img = img.convert("RGB")
        elif img.mode == "L":
            img = img.convert("RGB")

        w, h = img.size
        if w * h > MAX_IMAGE_PIXELS:
            raise ValueError("ความละเอียดรูปภาพสูงเกินกำหนด (ป้องกัน Image Bomb)")
        if max(w, h) > MAX_IMAGE_SIDE:
            scale = MAX_IMAGE_SIDE / float(max(w, h))
            img = img.resize((max(1, int(round(w * scale))), max(1, int(round(h * scale)))), Image.LANCZOS)
            w, h = img.size

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=88, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return {
            "ok": True,
            "kind": "image",
            "filename": filename,
            "width": w,
            "height": h,
            "data_url": f"data:image/jpeg;base64,{b64}",
        }

    # PDF -> pypdf with page cap
    if ext == ".pdf" or mime_l == "application/pdf":
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(raw))
        total_pages = len(reader.pages)
        page_limit = min(total_pages, MAX_PDF_PAGES)
        parts = []
        total_len = 0
        truncated = total_pages > MAX_PDF_PAGES
        for i in range(page_limit):
            txt = (reader.pages[i].extract_text() or "").strip()
            chunk = f"--- หน้า {i + 1} ---\n{txt}\n"
            if total_len + len(chunk) > MAX_DOC_CHARS:
                parts.append(chunk[: max(0, MAX_DOC_CHARS - total_len)])
                truncated = True
                break
            parts.append(chunk)
            total_len += len(chunk)
        full_text = "\n".join(parts).strip()
        return {
            "ok": True,
            "kind": "document",
            "filename": filename,
            "pages": total_pages,
            "chars": len(full_text),
            "truncated": truncated,
            "text": full_text,
        }

    # Excel -> ZIP-bomb check then openpyxl read-only
    if ext in (".xlsx", ".xlsm"):
        check_zip_safe(raw)
        import openpyxl

        wb = openpyxl.load_workbook(io.BytesIO(raw), data_only=True, read_only=True)
        parts = []
        total_len = 0
        truncated = False
        try:
            for name in wb.sheetnames:
                ws = wb[name]
                lines = [f"--- ชีต: {name} ---"]
                for row in ws.iter_rows(values_only=True):
                    if all(c is None or str(c).strip() == "" for c in row):
                        continue
                    lines.append(" | ".join("" if c is None else str(c) for c in row))
                    if total_len + sum(len(x) + 1 for x in lines) > MAX_DOC_CHARS:
                        truncated = True
                        break
                chunk = "\n".join(lines)
                if total_len + len(chunk) > MAX_DOC_CHARS:
                    parts.append(chunk[: max(0, MAX_DOC_CHARS - total_len)])
                    truncated = True
                    break
                parts.append(chunk)
                total_len += len(chunk)
                if truncated:
                    break
            sheet_count = len(wb.sheetnames)
        finally:
            wb.close()
        full_text = "\n\n".join(parts).strip()
        return {
            "ok": True,
            "kind": "document",
            "filename": filename,
            "sheets": sheet_count,
            "chars": len(full_text),
            "truncated": truncated,
            "text": full_text,
        }

    # Word (.docx) -> ZIP-bomb + XXE checks then stdlib XML parse
    if ext == ".docx":
        check_zip_safe(raw)
        ns = {"w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main"}
        with zipfile.ZipFile(io.BytesIO(raw)) as zf:
            info = zf.getinfo("word/document.xml")
            if info.file_size > MAX_XML_BYTES:
                raise ValueError("เนื้อหา XML ในไฟล์ DOCX ใหญ่เกินกำหนด")
            xml_bytes = zf.read(info)
        head_upper = xml_bytes[:4096].upper()
        if b"<!DOCTYPE" in head_upper or b"<!ENTITY" in head_upper:
            raise ValueError("ตรวจพบโครงสร้าง XML ที่ไม่ปลอดภัย (XXE Blocked)")
        lines = []
        root = ET.fromstring(xml_bytes)
        body = root.find("w:body", ns)
        if body is not None:
            for child in body:
                tag = child.tag.rsplit("}", 1)[-1]
                if tag == "p":
                    texts = [t.text for t in child.findall(".//w:t", ns) if t.text]
                    if texts:
                        lines.append("".join(texts))
                elif tag == "tbl":
                    for tr in child.findall(".//w:tr", ns):
                        cells = []
                        for tc in tr.findall("./w:tc", ns):
                            ct = [t.text for t in tc.findall(".//w:t", ns) if t.text]
                            cells.append("".join(ct).replace("\n", " ").strip())
                        lines.append(" | ".join(cells))
        full_text = "\n".join(lines).strip()
        truncated = len(full_text) > MAX_DOC_CHARS
        if truncated:
            full_text = full_text[:MAX_DOC_CHARS]
        return {
            "ok": True,
            "kind": "document",
            "filename": filename,
            "chars": len(full_text),
            "truncated": truncated,
            "text": full_text,
        }

    # Plain text / code / CSV / JSON / SQL / XML (never executed)
    if ext in TEXT_EXTS or mime_l.startswith("text/") or "json" in mime_l or "xml" in mime_l:
        if ext in {".exe", ".dll", ".bat", ".cmd", ".com", ".msi", ".vbs", ".scr", ".sys"}:
            raise ValueError(f"ไม่อนุญาตให้อัปโหลดไฟล์ '{filename}'")
        decoded = None
        for enc in ("utf-8-sig", "utf-8", "cp874", "latin-1"):
            try:
                decoded = raw.decode(enc)
                break
            except Exception:
                continue
        if decoded is None:
            decoded = raw.decode("utf-8", errors="replace")
        truncated = len(decoded) > MAX_DOC_CHARS
        if truncated:
            decoded = decoded[:MAX_DOC_CHARS]
        return {
            "ok": True,
            "kind": "document",
            "filename": filename,
            "chars": len(decoded),
            "truncated": truncated,
            "text": decoded,
        }

    raise ValueError(
        f"ไม่รองรับไฟล์ '{filename}' (รองรับรูปภาพ PNG/JPG/WEBP/GIF/BMP และเอกสาร PDF/DOCX/XLSX/CSV/TXT/JSON/SQL/โค้ด)"
    )


def main():
    try:
        req = json.loads(sys.stdin.buffer.read().decode("utf-8"))
        filename = str(req.get("filename") or "file").strip()
        mime = str(req.get("mime") or "").strip()
        b64 = str(req.get("data_base64") or "").strip()
        if "," in b64 and b64.startswith("data:"):
            b64 = b64.split(",", 1)[1]
        if not b64:
            raise ValueError("ไม่มีข้อมูลไฟล์")
        raw = base64.b64decode(b64, validate=False)
        res = extract_upload(filename, mime, raw)
        sys.stdout.buffer.write(json.dumps(res, ensure_ascii=False).encode("utf-8"))
        sys.stdout.buffer.flush()
    except ValueError as e:
        sys.stdout.buffer.write(json.dumps({"ok": False, "error": str(e), "status": 400}, ensure_ascii=False).encode("utf-8"))
        sys.stdout.buffer.flush()
        sys.exit(2)
    except Exception as e:
        sys.stdout.buffer.write(json.dumps({"ok": False, "error": f"อ่านไฟล์ไม่สำเร็จ: {e}", "status": 500}, ensure_ascii=False).encode("utf-8"))
        sys.stdout.buffer.flush()
        sys.exit(1)


if __name__ == "__main__":
    main()
