"""ตรวจ pack ของ Basalt หลังสร้าง

1) อ่านทุก section แล้วคำนวณ SHA-256 เทียบกับค่าที่สารบัญของ pack เก็บไว้ (ไฟล์เสีย/เขียนไม่ครบจะตกตรงนี้)
2) ถ้าให้ --base: บอกว่า section ไหนต่างจาก pack ฐาน (pack ที่สร้างด้วย rehead-thai-nvfp4.py ต้องต่างแค่ head_i8 กับ meta)

ใช้:
  python check-pack.py --tools TOOLS_DIR --pack NEW.basalt [--base BASE.basalt]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tools", required=True, help="โฟลเดอร์ tools ของซอร์ส Basalt (มี model_file.py)")
    ap.add_argument("--pack", required=True, help="pack ที่จะตรวจ")
    ap.add_argument("--base", help="pack ฐานที่ใช้เทียบ (ไม่ใส่ = ตรวจ SHA-256 อย่างเดียว)")
    a = ap.parse_args()

    sys.path.insert(0, str(Path(a.tools).resolve()))
    from model_file import ModelFile

    pack = ModelFile(a.pack, one_file=True)
    names = list(pack.names())
    meta = json.loads(pack.read("meta"))
    print(f"pack: {Path(a.pack).name}  {Path(a.pack).stat().st_size} bytes  {len(names)} sections  name={meta.get('name')!r}")

    bad = [n for n in names if not pack.verify(n)]
    for n in names:
        print(f"  {'FAIL' if n in bad else 'ok  '} {n:28s} {pack.section(n)[1]:>14d} bytes  sha256={pack.sections[n][2].hex() if isinstance(pack.sections[n][2], bytes) else pack.sections[n][2]}")
    print(f"sha256 check: {len(names) - len(bad)}/{len(names)} sections ok")

    diff = None
    if a.base:
        base = ModelFile(a.base, one_file=True)
        base_names = set(base.names())
        only_new = sorted(set(names) - base_names)
        only_base = sorted(base_names - set(names))
        diff = sorted(n for n in names if n in base_names and pack.sections[n][2] != base.sections[n][2])
        same = len([n for n in names if n in base_names]) - len(diff)
        print(f"vs base {Path(a.base).name}: same {same}, different {diff}, only in new {only_new}, only in base {only_base}")

    if bad or (diff is not None and sorted(diff) != ["head_i8", "meta"]):
        raise SystemExit("CHECK FAILED")
    print("CHECK PASSED")


if __name__ == "__main__":
    main()
