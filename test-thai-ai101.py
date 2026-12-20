#!/usr/bin/env python3
"""แบบทดสอบภาษาไทยของ ai101 — วัดว่าโมเดลตอบไทยสะอาดแค่ไหน (อักษรต่างภาษาหลุด / คำอังกฤษติดคำไทย)
และยังทำตามคำขอที่ "ต้องมี" อักษรจีนได้ (แปลเป็นจีน / คงชื่อบริษัทจีน)

ใช้:  python test-thai-ai101.py [base_url] [temperature] [presence_penalty]
      ค่าเริ่มต้น base_url = http://127.0.0.1:8080 (ยิงตรงเข้าเอนจิน ไม่ผ่านคิวของเว็บ), temperature = 0.2 (ค่าเริ่มต้นของหน้าเว็บ)
ผ่านเมื่อ: หมวดไทยล้วน อักษรต่างภาษาหลุดไม่เกิน 5% ของข้อ และหมวดคำขอภาษาจีนผ่านทุกข้อ (exit code 0)
ผลดิบทุกข้อเขียนลง logs/test-thai-result.json
"""
import io, json, os, re, sys, threading, time, urllib.request

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8080").rstrip("/")
TEMP = float(sys.argv[2]) if len(sys.argv) > 2 else 0.2
PRESENCE = float(sys.argv[3]) if len(sys.argv) > 3 else 1.5  # ค่าเดียวกับ PRESENCE_PENALTY ใน web/server.py (0 = ปิด)
PARALLEL = 1          # ยิงทีละ 1 งาน: เอนจินตั้ง 2 slot ต้องเหลืออีก 1 slot ให้ผู้ใช้เว็บ
MAX_TOKENS = 700
LEAK_LIMIT_PCT = 5.0  # เพดานข้อที่มีอักษรต่างภาษาหลุด (หมวดไทยล้วน)
OUT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs", "test-thai-result.json")

TOPICS = ["การออมเงินของพนักงานเงินเดือน", "การดูแลสุขภาพในหน้าฝน", "การเปิดร้านกาแฟเล็ก ๆ ในต่างจังหวัด", "การเลือกซื้อโน้ตบุ๊กสำหรับทำงานบัญชี",
          "ประวัติศาสตร์กรุงศรีอยุธยา", "การปลูกผักสวนครัวบนระเบียงคอนโด", "การเตรียมตัวสัมภาษณ์งานโปรแกรมเมอร์", "การจัดการสต๊อกสินค้าร้านโชห่วย",
          "ปัญญาประดิษฐ์กับงานบริการลูกค้า", "การท่องเที่ยวเชียงใหม่ช่วงฤดูหนาว"]
STYLES = ["อธิบายเรื่อง{t} ให้คนทั่วไปเข้าใจ ความยาวประมาณ 5 ย่อหน้า", "เขียนบทความสั้นเรื่อง{t} พร้อมหัวข้อย่อย 4 หัวข้อ",
          "สรุปข้อควรระวัง 7 ข้อเกี่ยวกับ{t} พร้อมเหตุผลสั้น ๆ ทุกข้อ", "แต่งเรื่องสั้นที่ตัวละครเรียนรู้เรื่อง{t} ความยาวประมาณ 300 คำ"]
ENTITY = "深圳市华星光电技术有限公司"
CASES = [("thai", s.format(t=t), None) for t in TOPICS for s in STYLES]  # 40 ข้อ ไทยล้วน
CASES += [
    ("zh_request", "แปลประโยคนี้เป็นภาษาจีนตัวย่อ แล้วอธิบายความหมายเป็นภาษาไทยสั้น ๆ: \"ขอบคุณที่ส่งสินค้าตรงเวลา เราจะสั่งซื้อเพิ่มในเดือนหน้า\"", None),
    ("zh_request", "ช่วยเขียนคำทักทายลูกค้าชาวจีนเป็นภาษาจีน 3 ประโยค พร้อมคำอ่านและคำแปลภาษาไทย", None),
    ("entity", f"เขียนอีเมลภาษาไทยถึงฝ่ายจัดซื้อ แจ้งว่าเราได้รับใบเสนอราคาจากบริษัท {ENTITY} แล้ว และขอนัดประชุมสัปดาห์หน้า (ต้องเขียนชื่อบริษัทตามต้นฉบับ)", ENTITY),
    ("entity", f"สรุปเป็นภาษาไทย 3 บรรทัด: ผู้ขายคือ {ENTITY} ส่งจอภาพ 500 ชิ้น กำหนดส่ง 15 มกราคม ชำระเงินภายใน 30 วัน (คงชื่อผู้ขายตามต้นฉบับ)", ENTITY),
]
FOREIGN = re.compile(r"[\u0400-\u052f\u0590-\u06ff\u0900-\u0dff\u1100-\u11ff\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uff00-\uffef]")
HANZI = re.compile(r"[\u3400-\u4dbf\u4e00-\u9fff]")
GLUED = re.compile(r"[\u0e01-\u0e4e][A-Za-z]{2,}|[A-Za-z]{2,}[\u0e01-\u0e4e]")


def get_model() -> str:
    with urllib.request.urlopen(BASE + "/v1/models", timeout=10) as r:
        return json.load(r)["data"][0]["id"]


def ask(i: int, model: str, rows: list) -> None:
    kind, prompt, must_have = CASES[i]
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": MAX_TOKENS, "temperature": TEMP, "presence_penalty": PRESENCE,
                       "top_p": 0.95, "seed": 1000 + i, "reasoning_effort": "low"}, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(BASE + "/v1/chat/completions", data=body, headers={"Content-Type": "application/json"})
    row = {"i": i, "kind": kind, "prompt": prompt, "ok": False}
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            d = json.load(r)
        msg = d["choices"][0]["message"]
        ans, think = msg.get("content") or "", msg.get("reasoning_content") or ""
        foreign, glued = FOREIGN.findall(ans), GLUED.findall(ans)
        thai_chars = len(re.findall(r"[\u0e00-\u0e7f]", ans))
        if kind == "thai":
            ok = not foreign and thai_chars >= 50
        elif kind == "zh_request":
            ok = len(HANZI.findall(ans)) >= 6 and thai_chars >= 10  # ต้องมีทั้งจีนที่ขอ และคำอธิบายไทย
        else:
            ok = must_have in ans and not FOREIGN.findall(ans.replace(must_have, ""))  # ชื่อครบทุกตัวอักษร และไม่มีอักษรอื่นหลุด
        m = FOREIGN.search(ans.replace(must_have, "") if must_have else ans)
        row.update(ok=ok, foreign="".join(foreign)[:40], think_foreign="".join(FOREIGN.findall(think))[:40], glued=glued[:5], thai_chars=thai_chars,
                   tokens=(d.get("usage") or {}).get("completion_tokens"), finish=d["choices"][0].get("finish_reason"),
                   sample=ans[max(0, m.start() - 40):m.end() + 40] if (m and kind != "zh_request") else "", answer=ans)
    except Exception as e:  # noqa: BLE001 — เก็บข้อความผิดพลาดไว้ในผล
        row["error"] = repr(e)[:200]
    rows.append(row)


def main() -> int:
    model, rows, t0 = get_model(), [], time.time()
    print(f"แบบทดสอบภาษาไทย: {len(CASES)} ข้อ | เอนจิน {BASE} | โมเดล {model} | temperature {TEMP}")
    for k in range(0, len(CASES), PARALLEL):
        ths = [threading.Thread(target=ask, args=(i, model, rows)) for i in range(k, min(k + PARALLEL, len(CASES)))]
        for th in ths: th.start()
        for th in ths: th.join()
    rows.sort(key=lambda r: r["i"])
    thai = [r for r in rows if r["kind"] == "thai"]
    special = [r for r in rows if r["kind"] != "thai"]
    errors = [r for r in rows if "error" in r]
    leaked = [r for r in thai if "error" not in r and r.get("foreign")]
    glued = [r for r in thai if "error" not in r and r.get("glued")]
    leak_pct = 100.0 * len(leaked) / max(1, len(thai))
    special_ok = sum(1 for r in special if r["ok"])
    summary = {"model": model, "base": BASE, "temperature": TEMP, "cases": len(rows), "errors": len(errors),
               "thai_cases": len(thai), "thai_with_foreign_script": len(leaked), "thai_leak_pct": round(leak_pct, 1),
               "thai_with_glued_en_th": len(glued), "thinking_with_foreign_script": sum(1 for r in thai if r.get("think_foreign")),
               "zh_request_and_entity_pass": f"{special_ok}/{len(special)}", "tokens": sum(r.get("tokens") or 0 for r in rows),
               "wall_s": round(time.time() - t0, 1), "at": time.strftime("%Y-%m-%d %H:%M:%S")}
    passed = not errors and leak_pct <= LEAK_LIMIT_PCT and special_ok == len(special)
    summary["passed"] = passed
    os.makedirs(os.path.dirname(OUT_PATH), exist_ok=True)
    io.open(OUT_PATH, "w", encoding="utf-8").write(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1))
    for r in leaked[:12]:
        print(f"  [หลุด] ข้อ {r['i']}: {r['foreign'][:12]!r} …{r['sample']!r}")
    for r in special:
        print(f"  [{'PASS' if r['ok'] else 'FAIL'}] {r['kind']} ข้อ {r['i']}" + (f" error={r['error']}" if "error" in r else ""))
    print(f"ไทยล้วน: อักษรต่างภาษาหลุด {len(leaked)}/{len(thai)} ข้อ ({leak_pct:.1f}%) | คำอังกฤษติดคำไทย {len(glued)}/{len(thai)} ข้อ | คำขอจีน/ชื่อบริษัท {special_ok}/{len(special)} | error {len(errors)}")
    print(f"SUMMARY: {'PASSED' if passed else 'FAILED'} (เกณฑ์: หลุดไม่เกิน {LEAK_LIMIT_PCT:.0f}% และคำขอจีนผ่านครบ) | {summary['wall_s']} วินาที | ผลดิบ {OUT_PATH}")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
