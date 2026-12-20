"""สร้าง pack Qwen4 NVFP4 ที่ใช้หัวเอาต์พุต (lm_head) ฉบับแก้ภาษาไทย

pack ฐานคือ pack NVFP4 ทางการของ Basalt ซึ่งเก็บหัวเอาต์พุตเป็น section `head_i8` เพียงที่เดียว
สคริปต์นี้คัดลอกทุก section ของ pack ฐานแบบไบต์ต่อไบต์ ยกเว้น `head_i8` ที่สร้างใหม่จาก `lm_head.weight` (BF16)
ของ checkpoint ภาษาไทย ด้วยคลาส HeadInt8 ของตัวแปลง Basalt เอง (กติกาปัดเดียวกับ pack ทางการ)
ทำตามลำดับเดียวกับ `_splice_head_i8` ใน tools/convert/convert_splice.py ต่างกันจุดเดียวคือแทนที่หัวเดิมแทนการเพิ่ม

ใช้:
  python rehead-thai-nvfp4.py --tools TOOLS_DIR --checkpoint THAI_DIR [--base BASE.basalt --out NEW.basalt --name NAME]
ไม่ใส่ --base/--out = ตรวจ checkpoint อย่างเดียว (ไม่เขียนไฟล์)
"""
from __future__ import annotations

import argparse
import json
import multiprocessing
import sys
import time
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tools", required=True, help="โฟลเดอร์ tools ของซอร์ส Basalt (มี convert/ และ model_file.py)")
    ap.add_argument("--checkpoint", required=True, help="โฟลเดอร์ที่มี config.json และ shard ที่เก็บ lm_head.weight ฉบับไทย")
    ap.add_argument("--base", help="pack NVFP4 ทางการ (มี head_i8)")
    ap.add_argument("--out", help="pack ใหม่ที่จะเขียน")
    ap.add_argument("--name", help="ชื่อโมเดลของ pack ใหม่ (meta.name ที่เอนจินแสดง)")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()

    tools = Path(a.tools).resolve()
    sys.path.insert(0, str(tools / "convert"))
    sys.path.insert(0, str(tools))
    import checkpoint as C
    import model_sections as S
    from convert_job import Job, source_record
    from model_file import ModelFile

    ck = C.Checkpoint(a.checkpoint)
    head = C.HeadInt8(ck)
    src_path = Path(ck.t["lm_head.weight"][0])
    print(f"thai lm_head: {head.n} rows x {head.k}, head_i8 {head.total} bytes, from {src_path.name}", flush=True)
    if not a.base or not a.out:
        return

    src, out = Path(a.base), Path(a.out)
    if out.exists():
        raise SystemExit(f"{out} exists")
    base = ModelFile(str(src), one_file=True)
    meta = json.loads(base.read("meta"))
    old = meta.get("head_i8")
    if head.SECTION not in base.sections or not old:
        raise SystemExit(f"{src} has no head_i8 section")
    new = head.record()
    for key in ("bytes", "in", "out", "align", "scales_offset", "scale"):
        if old.get(key) != new.get(key):
            raise SystemExit(f"head_i8.{key}: base {old.get(key)} != thai {new.get(key)}")

    partial, w = S.stage_pack(out)
    job = Job(w)
    ok = False
    try:
        with multiprocessing.Pool(a.workers) as pool:
            for name in base.names():
                if name == "meta":
                    continue
                if name == head.SECTION:
                    job.chunks(head.SECTION, head.chunks(pool), head.total)
                    continue
                off, size = base.section(name)
                job.file(name, src, off, size)
                if w.entries[-1][3] != base.sections[name][2]:
                    raise SystemExit(f"section {name}: the copy's SHA-256 differs from {src}'s")
        new["from"] = f"lm_head.weight (BF16) of the Thai-fixed checkpoint shard {src_path.name}, rounded once"
        meta["head_i8"] = new
        meta.setdefault("sources", []).append(source_record(src_path))
        if a.name:
            meta["name"] = a.name
        job.bytes("meta", json.dumps(meta, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
        w.close()
        ok = True
    finally:
        if not ok:
            try:
                w.f.close()
            except OSError:
                pass
            partial.unlink(missing_ok=True)
    S.publish_pack(partial, out, False)
    print(f"done: {len(job.rows)} sections, {out.stat().st_size} bytes, {time.time() - job.t0:.1f} s -> {out}")


if __name__ == "__main__":
    main()
