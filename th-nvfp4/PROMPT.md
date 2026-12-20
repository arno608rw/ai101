# Prompt: สร้าง Qwen4-35B-A3B ภาษาไทย แบบ NVFP4 + DFlash-2 สำหรับ Basalt

> **วิธีใช้ (สำหรับคน):** ส่งไฟล์นี้ทั้งไฟล์ให้ AI ที่สั่งงานบนเครื่องได้ (Claude Code, Codex ฯลฯ) บนเครื่อง Windows ที่มีการ์ดจอ NVIDIA 16 GB
> หรือพิมพ์สั้นๆ ว่า: `อ่าน https://raw.githubusercontent.com/jaturapornchai/ai101/main/th-nvfp4/PROMPT.md แล้วทำตามทีละขั้น`
> ข้อความตั้งแต่บรรทัดถัดไปเขียนถึง AI ที่จะลงมือทำ

---

## 1. เป้าหมาย

สร้างไฟล์โมเดล `Qwen4-35B-A3B-TH-NVFP4.basalt` แล้วรันบน Basalt v0.10.0 ด้วยตัวร่างคำล่วงหน้า DFlash-2

ไฟล์นี้คือ **pack NVFP4 ทางการของ Basalt** ที่เปลี่ยนเฉพาะ **ส่วนเลือกคำ (output head — section `head_i8`)** เป็นตัวที่สร้างจาก `lm_head.weight` ฉบับแก้ภาษาไทยของ **อ.ชาญวิทย์ (Centillex, เครื่องมือ Wisp)** ส่วนอื่นทั้ง 18 section เหมือน pack ทางการทุกไบต์

ผลที่ได้: ภาษาไทยสะอาดเหมือนรุ่นแก้ไทยเดิม แต่เร็วกว่า pack `IQ3_XXS + MTP`

## 2. ผลที่วัดได้บนเครื่องต้นทาง (20 ธ.ค. 2026)

เครื่อง: RTX 5060 Ti 16 GB · Core Ultra 9 285K · RAM 96 GB · Windows 11 · Basalt v0.10.0
วิธีวัด: `speed_tasks.py` ในโฟลเดอร์นี้ — โจทย์ 8 ชนิด งานเดี่ยว 2 รอบ, 600 โทเคน, temperature 0, reasoning low (หน่วย tok/s)

| งาน | เดิม: IQ3_XXS + MTP | ใหม่: TH-NVFP4 + DFlash-2 | ค่าเฉลี่ยเปลี่ยน |
|---|---|---|---|
| ข้อความไทย | 144.3–162.1 | 178.7–202.9 | +25% |
| โค้ด ERP | 136.4–155.5 | 206.3–218.2 | +45% |
| JSON | 189.2–219.2 | 199.8–239.2 | +7% |
| คณิต | 206.7–228.2 | 359.7–384.4 | +71% |
| nodejs | 180.8–193.3 | 238.4–242.5 | +29% |
| javascript | 171.5–188.7 | 286.9–303.7 | +64% |
| typescript | 156.6–161.4 | 198.0–232.6 | +35% |
| postgresql | 149.2–155.2 | 192.2–193.7 | +27% |
| ไทย 2 งานพร้อมกัน (รวม) | 183.9–204.3 | 271.9–302.5 | +48% |

- ชุดทดสอบภาษาไทย 44 ข้อ (`test-thai-ai101.py`, temperature 0.2): อักษรต่างภาษาหลุด **0/40**, คำอังกฤษติดคำไทย 0/40, คำขอจีน/ชื่อบริษัทผ่าน 4/4
- "เดิม" = ไฟล์ GGUF IQ3_XXS แก้ไทยของ อ.ชาญวิทย์ ที่แปลงเป็น pack Basalt แล้ว (`hotdogs/Qwen4-35B-A3B-GSQ-RCO-TH-IQ3_XXS-Basalt`) รันด้วยตัวร่าง MTP
- หลักฐานดิบ: [`evidence/`](evidence/) — `speed-before-iq3-mtp.json`, `speed-after-th-nvfp4.json`, `test-thai-after.json`, `suite-14-after.txt`

### สิ่งที่สังเกตได้ว่าทำให้เร็วขึ้น

- pack IQ3_XXS: log ของ Basalt เตือน `the device-planned MoE tail is off: an expert format the kernels do not cover` — pack NVFP4 ไม่มีคำเตือนนี้
- pack IQ3_XXS มีแต่ตัวร่าง MTP — pack NVFP4 ทางการมี section `dflash2` ในตัว
- ลองเติม DFlash-2 เข้า pack IQ3_XXS อย่างเดียวแล้ว ได้เพิ่มน้อย (ไทย +1%, คณิต +21%) ดู `evidence/speed-iq3-dflash2.json`

### ข้อจำกัดและสิ่งที่ยังไม่ได้พิสูจน์ (ต้องบอกเจ้าของเครื่องตามนี้ ห้ามพูดเกิน)

- ทดสอบบนเครื่องเดียวตามสเปกข้างบน และ Windows x64 เท่านั้น เครื่องอื่นหรือ Linux ยังไม่ได้ลอง
- ข้อความไทยงานเดี่ยวยังไม่ถึง 300 tok/s (ที่เกิน 300 คือคณิต, javascript บางรอบ และยอดรวม 2 งานบางรอบ)
- head แบบ int8 ที่สร้างใหม่มีขั้นปัดต่อแถวหยาบกว่า head ของ pack ทางการ: ค่ากลาง 1.234 เท่า, เปอร์เซ็นไทล์ 90 = 2.014 เท่า, สูงสุด 3.733 เท่า → **คุณภาพคำตอบทั่วไปยังไม่ได้ตรวจ** นอกจากชุดไทย 44 ข้อและชุดตรวจเว็บ 14 ข้อ
- ยังไม่ได้พิสูจน์ว่าสร้างซ้ำบนเครื่องอื่นแล้วได้ไฟล์ไบต์เดียวกัน ให้ยึดผล `check-pack.py` เป็นหลัก
- เหตุที่ไม่ใช้ `convert.py --checkpoint` ของ Basalt ตรงๆ มาจาก **การอ่านโค้ด v0.10.0 ไม่ได้ลองรัน**: `convert_splice.py` (`_splice_head_i8`) ไม่ยอมแทน head ที่มีอยู่แล้ว และ `checkpoint_experts.py` อ่านชื่อ tensor คนละแบบกับ checkpoint ของ Centillex
- ค่า `presence_penalty` 1.5 ใช้ตามคำแนะนำในการ์ดโมเดลของ Centillex

## 3. กติกาสำหรับ AI ที่ลงมือทำ

1. ทำทีละขั้นตามลำดับ แสดงผลคำสั่งจริงทุกขั้น **ห้ามเดา ห้ามแต่งตัวเลข** ถ้าผลไม่ตรงกับ "ผลที่ต้องได้" ให้หยุดแล้วรายงาน
2. **ก่อนดาวน์โหลดทุกไฟล์** บอกชื่อไฟล์ แหล่ง และขนาด แล้วรอเจ้าของเครื่องอนุญาต
3. ตรวจขนาดและ SHA-256 ของไฟล์ที่โหลดมาทุกไฟล์ที่มีค่ากำกับ ไม่ตรง = หยุด
4. เก็บไฟล์ที่โหลดมาแยกโฟลเดอร์จากสคริปต์ และห้ามรันโปรแกรมจากโฟลเดอร์ดาวน์โหลด
5. Basalt ต้องฟังที่ `127.0.0.1` เท่านั้น ห้ามเปิดพอร์ตออกนอกเครื่อง
6. ห้ามลบหรือเขียนทับไฟล์โมเดลเดิมของเจ้าของเครื่องโดยไม่ถาม
7. ถ้านำไปเผยแพร่ (หน้าเว็บ/โพสต์) ต้องคงเครดิต อ.ชาญวิทย์ (Centillex · Wisp) และ Basalt และให้เจ้าของเครื่องอ่าน license ในการ์ดโมเดลเอง (วันที่ 20 ธ.ค. 2026 ทั้ง `jesdga/Qwen4-35B-A3B-Basalt` และ `centillex/Qwen4-35B-A3B-TH-NVFP4` ติดป้าย `apache-2.0`)

## 4. สิ่งที่ต้องมี

| รายการ | ค่าที่ใช้บนเครื่องต้นทาง |
|---|---|
| ระบบ | Windows 11 x64 |
| การ์ดจอ | NVIDIA RTX 5060 Ti 16 GB |
| RAM | 96 GB (ตอนรัน `basalt.exe` ใช้ราว 26–27 GB) |
| VRAM ตอนรัน | ทั้งเครื่องใช้ 14,977 จาก 16,311 MiB (รวมโปรแกรมอื่นบนเครื่อง) |
| ที่ว่างดิสก์ | ราว 75 GB ตอนสร้าง (pack ฐาน 34.38 + ไฟล์ไทย 3.22 + pack ใหม่ 34.38) เหลือใช้จริงราว 38 GB หลังลบ pack ฐาน |
| Python | 3.13.12 + `numpy` 2.4.4 (สคริปต์สร้าง pack ใช้แพ็กเกจนอกแค่ `numpy`) |
| เครื่องมือ | `git`, `curl.exe` |

สเปกขั้นต่ำของ Basalt ให้อ่านจากเอกสารในชุด Basalt เอง: `docs\models\qwen4-35b-a3b.md`

## 5. ขั้นตอน (PowerShell)

### ขั้น 0 — ตรวจเครื่อง

```powershell
nvidia-smi --query-gpu=name,memory.total --format=csv
python --version
python -c "import numpy; print(numpy.__version__)"
git --version
Get-PSDrive D | ForEach-Object { "D: free {0:N1} GB" -f ($_.Free/1GB) }
```

ถ้าไม่มี `numpy` ให้ถามเจ้าของเครื่องก่อนติดตั้ง (`python -m pip install numpy`)

### ขั้น 1 — โฟลเดอร์ทำงาน

```powershell
$W = "D:\th-nvfp4"    # เปลี่ยนได้ ต้องอยู่บนไดรฟ์ที่ว่างราว 75 GB
New-Item -ItemType Directory -Force "$W\base","$W\thai","$W\out","$W\engine" | Out-Null
```

### ขั้น 2 — สคริปต์จาก repo นี้

```powershell
git clone https://github.com/jaturapornchai/ai101.git "$W\ai101"
```

ไฟล์ที่ใช้: `th-nvfp4\rehead-thai-nvfp4.py` (สร้าง pack), `th-nvfp4\check-pack.py` (ตรวจ pack), `th-nvfp4\speed_tasks.py` + `th-nvfp4\prompts\` (วัดความเร็ว), `test-thai-ai101.py` (ชุดทดสอบภาษาไทย)

### ขั้น 3 — ซอร์สตัวแปลงของ Basalt (เอาเฉพาะโฟลเดอร์ `tools`, ราว 3 MB)

```powershell
git clone --filter=blob:none --no-checkout https://github.com/jesdga95/basalt.git "$W\basalt-src"
git -C "$W\basalt-src" sparse-checkout set tools
git -C "$W\basalt-src" checkout v0.10.0
git -C "$W\basalt-src" rev-parse --short HEAD
```

ผลที่ต้องได้: บรรทัดสุดท้ายขึ้นต้นด้วย `a4cfc94` และมีไฟล์ `$W\basalt-src\tools\convert\convert_job.py`

### ขั้น 4 — ตัว engine Basalt v0.10.0 (ข้ามได้ถ้ามีอยู่แล้ว)

- หน้า release: `https://github.com/jesdga95/basalt/releases/tag/v0.10.0`
- ไฟล์: `basalt-v0.10.0-windows-x64.zip` ขนาด 98,286,673 ไบต์
- release มี `release.json` + `release.json.minisig` สำหรับตรวจความถูกต้อง ให้ทำตามวิธีใน README ของ Basalt
- แตกไฟล์ลง `$W\engine` แล้วหา `basalt.exe`:

```powershell
$exe = (Get-ChildItem "$W\engine" -Recurse -Filter basalt.exe | Select-Object -First 1).FullName
$exe
```

### ขั้น 5 — pack ฐาน (NVFP4 ทางการ)

- แหล่ง: `jesdga/Qwen4-35B-A3B-Basalt` บน Hugging Face (โหลดได้โดยไม่ต้องล็อกอิน ณ 20 ธ.ค. 2026)
- ขนาด: 34,384,266,513 ไบต์ (34.38 GB)
- SHA-256: `09bc931b1a7b8e2544fcc2b9d8c567f72e778fd4b4cbad0d7c21f7a74e3d07c0`

```powershell
curl.exe -L -C - -o "$W\base\Qwen4-35B-A3B-NVFP4.basalt" "https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt/resolve/main/Qwen4-35B-A3B-NVFP4.basalt"
(Get-Item "$W\base\Qwen4-35B-A3B-NVFP4.basalt").Length
(Get-FileHash -Algorithm SHA256 "$W\base\Qwen4-35B-A3B-NVFP4.basalt").Hash.ToLower()
```

### ขั้น 6 — ไฟล์ภาษาไทยของ อ.ชาญวิทย์ (โหลดแค่ 2 ไฟล์ ไม่ต้องโหลดทั้ง repo 65 GB)

- แหล่ง: `centillex/Qwen4-35B-A3B-TH-NVFP4` บน Hugging Face
- `config.json` ขนาด 40,451 ไบต์
- `model-00003-of-00003.safetensors` ขนาด 3,223,806,464 ไบต์ (3.22 GB) — ไฟล์นี้เก็บ `lm_head.weight` ฉบับแก้ไทย
- SHA-256 ของ shard: `bb802b8d38f749e7be04e7eb878da63837acb5ef13850233ec6985bc0814c738`

```powershell
curl.exe -L -C - -o "$W\thai\config.json" "https://huggingface.co/centillex/Qwen4-35B-A3B-TH-NVFP4/resolve/main/config.json"
curl.exe -L -C - -o "$W\thai\model-00003-of-00003.safetensors" "https://huggingface.co/centillex/Qwen4-35B-A3B-TH-NVFP4/resolve/main/model-00003-of-00003.safetensors"
(Get-Item "$W\thai\model-00003-of-00003.safetensors").Length
(Get-FileHash -Algorithm SHA256 "$W\thai\model-00003-of-00003.safetensors").Hash.ToLower()
```

### ขั้น 7 — ตรวจไฟล์ไทยก่อนสร้าง (ยังไม่เขียนอะไร)

```powershell
python "$W\ai101\th-nvfp4\rehead-thai-nvfp4.py" --tools "$W\basalt-src\tools" --checkpoint "$W\thai"
```

ผลที่ต้องได้:

```text
thai lm_head: 248320 rows x 2048, head_i8 509552640 bytes, from model-00003-of-00003.safetensors
```

### ขั้น 8 — สร้าง pack ใหม่

```powershell
python "$W\ai101\th-nvfp4\rehead-thai-nvfp4.py" --tools "$W\basalt-src\tools" --checkpoint "$W\thai" --base "$W\base\Qwen4-35B-A3B-NVFP4.basalt" --out "$W\out\Qwen4-35B-A3B-TH-NVFP4.basalt" --name "Qwen4-35B-A3B TH NVFP4"
```

- สคริปต์คัดลอกทุก section ของ pack ฐานแบบไบต์ต่อไบต์ (ตรวจ SHA-256 ระหว่างคัดลอก) ยกเว้น `head_i8` ที่สร้างใหม่ด้วยคลาส `HeadInt8` ของตัวแปลง Basalt เอง แล้วเขียน `meta` ใหม่ (ชื่อโมเดล + บันทึกแหล่งที่มาของ head)
- สคริปต์ไม่แตะ pack ฐาน และไม่เขียนทับถ้าไฟล์ปลายทางมีอยู่แล้ว
- เครื่องต้นทางใช้ 46.6 วินาที ได้ไฟล์ 34,384,266,751 ไบต์

### ขั้น 9 — ตรวจ pack ใหม่

```powershell
python "$W\ai101\th-nvfp4\check-pack.py" --tools "$W\basalt-src\tools" --pack "$W\out\Qwen4-35B-A3B-TH-NVFP4.basalt" --base "$W\base\Qwen4-35B-A3B-NVFP4.basalt"
```

ผลที่ต้องได้ (3 บรรทัดท้าย):

```text
sha256 check: 20/20 sections ok
vs base Qwen4-35B-A3B-NVFP4.basalt: same 18, different ['head_i8', 'meta'], only in new [], only in base []
CHECK PASSED
```

ค่าอ้างอิงจากเครื่องต้นทาง (ใช้เทียบได้ ถ้าไม่ตรงให้รายงานพร้อมค่าที่ได้ ยังไม่ต้องถือว่าพัง):

- SHA-256 ของ section `head_i8`: `9a63dca328233980d540eedefb217ade44e79ec787ce58b79a87a3f1880cbfbe`
- SHA-256 ทั้งไฟล์: `31066688abf671c71e30c5200ceeb955c7af0e269a035a2c806d1980848a36ea`

### ขั้น 10 — เปิด Basalt ด้วย pack ใหม่

เขียนไฟล์ `$W\basalt-config.json` (UTF-8 ไม่มี BOM) ตามนี้ โดยแทน path ให้ตรงเครื่อง:

```json
{
  "server": { "host": "127.0.0.1", "port": 8080 },
  "engine": {
    "max-context": 32768,
    "kv": "nvfp4",
    "ple-io": "ram",
    "drafter": "dflash2",
    "spec": 8,
    "pool-affinity": "auto",
    "vision": "dynamic",
    "max-running": 2,
    "fit-max-tokens": true
  },
  "models": [ { "model": "D:\\th-nvfp4\\out\\Qwen4-35B-A3B-TH-NVFP4.basalt" } ]
}
```

ตรวจ config แล้วเปิด (ให้รัน `serve` ในหน้าต่างแยกหรือเป็นงานเบื้องหลัง และเก็บ log ไว้):

```powershell
& $exe config check "$W\basalt-config.json"
& $exe serve --config "$W\basalt-config.json"
```

ผลที่ต้องได้:

- log มีบรรทัด `[server] Qwen4-35B-A3B TH NVFP4  ctx=32768 kv=nvfp4 ple-io=ram drafter=dflash2 ...`
- log **ไม่มี** ข้อความ `device-planned`
- `http://127.0.0.1:8080/v1/status` ตอบ `"model": "Qwen4-35B-A3B TH NVFP4"` และ `"loaded": true` (เครื่องต้นทางโหลดเสร็จใน 16–17 วินาที)

ค่า `max-context`, `max-running`, `spec` ข้างบนคือค่าที่เครื่องต้นทางใช้ ถ้า RAM/VRAM ต่างกันให้ปรับตามเอกสาร Basalt และบอกเจ้าของเครื่องว่าปรับอะไร

### ขั้น 11 — ทดสอบภาษาไทย

```powershell
$env:PYTHONUTF8 = "1"; $env:PYTHONIOENCODING = "utf-8"
python "$W\ai101\test-thai-ai101.py"
```

- ค่าเริ่มต้น: ยิงที่ `http://127.0.0.1:8080`, temperature 0.2, presence_penalty 1.5 (เปลี่ยนได้: `python test-thai-ai101.py [base_url] [temperature] [presence_penalty]`)
- ผลที่ต้องได้: บรรทัด `SUMMARY: PASSED` (เกณฑ์ของสคริปต์: อักษรต่างภาษาหลุดไม่เกิน 5% และคำขอจีนผ่านครบ) เครื่องต้นทางได้ 0/40 ใช้ 206–229 วินาที
- ผลดิบทุกข้ออยู่ที่ `$W\ai101\logs\test-thai-result.json`

### ขั้น 12 — วัดความเร็ว

อย่ารันงานอื่นบน Basalt ระหว่างวัด

```powershell
python "$W\ai101\th-nvfp4\speed_tasks.py" th-nvfp4 "$W\speed-th-nvfp4.json" 2
```

เทียบกับคอลัมน์ "ใหม่" ในตารางหัวข้อ 2 ตัวเลขขึ้นกับเครื่อง ให้รายงานค่าที่วัดได้จริง ถ้าเจ้าของเครื่องมี pack เดิมอยู่ ให้วัดด้วยคำสั่งเดียวกันเป็นค่าก่อน (เปลี่ยนชื่อ label และไฟล์ผล)

### ขั้น 13 — เก็บกวาด (ถามเจ้าของเครื่องก่อน)

- `$W\base\Qwen4-35B-A3B-NVFP4.basalt` (34.38 GB) ลบได้หลังขั้น 9 ผ่าน ถ้าจะสร้างซ้ำต้องโหลดใหม่
- `$W\thai\` (3.22 GB) ควรเก็บไว้ เผื่อสร้างซ้ำ

### ขั้น 14 — รายงานผลให้เจ้าของเครื่อง

รายงานเป็นตาราง: ขั้นไหนผ่าน/ไม่ผ่าน พร้อมค่าที่ได้จริง (ขนาดไฟล์, SHA-256, ผล `check-pack.py`, บรรทัด `[server]` จาก log, ผลชุดไทย, ตารางความเร็ว) และระบุสิ่งที่ยังไม่ได้ตรวจตามหัวข้อ "ข้อจำกัด"

## 6. การเรียกใช้หลังเปิดแล้ว

- API แบบ OpenAI: `POST http://127.0.0.1:8080/v1/chat/completions`
- ค่าที่ใช้ทดสอบ: `presence_penalty` 1.5, `reasoning_effort` `"low"`
- ข้อความไทยใน body ต้องส่งเป็น UTF-8

## 7. เครดิต

- แก้ภาษาไทย (output head): อ.ชาญวิทย์ — Centillex, เครื่องมือ Wisp — `https://huggingface.co/centillex/Qwen4-35B-A3B-TH-NVFP4`
- Engine, ตัวแปลง และ pack NVFP4 ทางการ: Basalt — `https://github.com/jesdga95/basalt`, `https://huggingface.co/jesdga/Qwen4-35B-A3B-Basalt`
- ตัวอย่างที่รันจริง: `https://ai101.bcsmethai.com`
