# Basalt AI Playground

เว็บทดลองใช้ AI ภาษาไทยที่รัน **โมเดลบนเครื่อง PC ส่วนตัวเครื่องเดียว 100%** ไม่เรียก Cloud API ภายนอก พิมพ์คำสั่งหรือแนบไฟล์/รูป แล้วดูคำตอบไหลออกมาแบบสด พร้อมดูสถิติการทำงานของ GPU ได้ในหน้าเดียว
โมเดลคือ Qwen4-35B-A3B (NVFP4) ทำงานบนเอนจิน Basalt v0.10.0 ร่วมกับ DFlash-2 (speculative decoding)

**ลองใช้งาน:** https://ai101.bcsmethai.com

![หน้าหลักของ Basalt AI Playground](screenshots/01-main.jpg)

> **หมายเหตุเรื่องซอร์สโค้ด:** repo นี้มีเฉพาะ README และภาพประกอบ **ซอร์สโค้ดยังไม่เผยแพร่** เอกสารนี้อธิบายการทำงานจากโค้ดจริงของโปรเจกต์ เพื่อให้เข้าใจว่าระบบทำอะไร ไม่ใช่คู่มือติดตั้ง

---

## 1. Objective (เป้าหมาย)

- ให้คนทั่วไปลองใช้ AI ขนาดใหญ่ที่รันบนเครื่องส่วนตัว (GPU การ์ดเดียว 16 GB) ผ่านหน้าเว็บภาษาไทยที่ใช้ง่าย
- แสดงให้เห็นความเร็วจริง (tok/s, TTFT, อุณหภูมิ, พลังงาน) ไม่ซ่อนตัวเลข
- เปิด API แบบ OpenAI-compatible ให้เพื่อนๆ ลองต่อกับโค้ดตัวเองได้ โดยมีระบบคิวและลิมิตกันเครื่องล้ม
- ข้อมูลทั้งหมดอยู่บนเครื่องเดียว ไม่ส่งไปบริการ AI ภายนอก

## 2. ฟีเจอร์

### 2.1 โจทย์ตัวอย่าง 20 ข้อ

แถบด้านซ้ายมีปุ่มโจทย์สำเร็จรูป 20 ข้อ แบ่ง 4 หมวด (กดแล้วเติมคำสั่งให้ทันที มีปุ่มสุ่มโจทย์ด้วย)

| หมวด | จำนวน | ตัวอย่าง |
|---|---|---|
| โจทย์ยาก | 6 | ปริศนาตรรกะ, Bayes + EV, จับผิดโค้ด Race/SQLi/Float, จัดเส้นทางรถส่งของ (VRP), ทฤษฎีเกม, ยาตีกัน |
| ธุรกิจ/บัญชี | 6 | กระแสเงินสด SME, VAT 7% + ใบลดหนี้, หัก ณ ที่จ่าย, ความเสี่ยงสัญญา, จุดคุ้มทุน, ร่างข้อความธุรกิจ |
| โค้ด/ระบบ | 5 | ออกแบบระบบ 500 สาขา, โค้ด ERP (TS + PG), จูน SQL 40M แถว, Refactor, JSON ใบแจ้งหนี้ |
| HTML/แอป | 3 | แดชบอร์ดสรุป Q4, แอปคิด VAT/WHT, เกมงู |

### 2.2 ปรับพารามิเตอร์

| พารามิเตอร์ | ค่าที่เลือกได้ในหน้าเว็บ | ค่าเริ่มต้น |
|---|---|---|
| ระดับการคิด (Reasoning) | `low`, `none`, `high`, `xhigh` | `low` |
| Temperature | 0 – 1.5 (ขั้นละ 0.05) | 0.20 |
| Max Tokens | 64 – 16,384 (ขั้นละ 64) | 16,384 |
| System Prompt | แก้ข้อความได้ | มีค่าตั้งต้นให้ |

### 2.3 แนบไฟล์ / วางรูป

แนบด้วยปุ่ม ลากวาง หรือ Ctrl+V ฝั่งหน้าเว็บจำกัดไฟล์ละ 18 MB (`web/index.html`) ไฟล์จะถูกส่งให้ตัวแกะไฟล์ที่แยก process ก่อนนำข้อความเข้าบทสนทนา

| ชนิดไฟล์ | วิธีอ่าน |
|---|---|
| รูป (png, jpg, jpeg, webp, gif, bmp) | ปรับเป็น JPEG ด้านยาวสุดไม่เกิน 1,600 px ส่งให้โมเดล Vision |
| PDF | ดึงข้อความ สูงสุด 50 หน้า |
| Excel (.xlsx, .xlsm) | อ่านทุกชีตเป็นข้อความ (ข้ามแถวว่าง) |
| Word (.docx) | ดึงข้อความ/ตาราง |
| ข้อความ/โค้ด (.txt .md .csv .json .py .html .sql ฯลฯ) | อ่านเป็นข้อความ |

ข้อความที่แกะได้จากเอกสารตัดที่ 60,000 ตัวอักษร

### 2.4 คำตอบแบบสตรีม + ปุ่ม "ถามต่อ"

คำตอบไหลออกมาสดแบบ SSE ท้ายคำตอบหน้าเว็บจะขอให้โมเดลเสนอคำถามต่อยอด 3 ข้อ (ใช้ตัวคั่น `[[คำถามต่อไป]]`) แล้วแสดงเป็นปุ่ม กดเพื่อถามต่อได้ทันที

![คำตอบและปุ่มถามต่อ](screenshots/02-chat-followups.jpg)

### 2.5 การ์ดโค้ด + HTML Preview

บล็อกโค้ดแสดงเป็นการ์ดมีปุ่มคัดลอก ถ้าคำตอบเป็น HTML จะมีปุ่ม "แสดงผล HTML" / "ดูโค้ด" เพื่อเรนเดอร์ผลลัพธ์ในกรอบ iframe ที่ตั้ง `sandbox="allow-scripts"` และมีปุ่ม "ขยาย" ให้กรอบใหญ่ขึ้น

![การ์ดโค้ดและ HTML Preview](screenshots/03-html-preview.jpg)

ปุ่ม "เต็มจอ" ขยายกรอบเต็มหน้าต่างด้วย CSS (และใช้ Fullscreen API ถ้าเบราว์เซอร์รองรับ) เหมาะกับการดูแดชบอร์ดหรือเกมที่โมเดลสร้าง

![HTML Preview โหมดเต็มจอ](screenshots/04-html-fullscreen.jpg)

### 2.6 คิวงานแบบมองเห็นได้

เครื่องเดียวรับงานพร้อมกันได้ 2 งาน งานที่เกินจะเข้าคิวตามลำดับก่อนหลัง (FIFO) หน้าเว็บแสดงการ์ดรอคิวพร้อมแอนิเมชัน บอกลำดับของคุณและจำนวนงานที่รออยู่ เมื่อถึงคิวการ์ดจะแจ้งว่าถึงคิวแล้วและเริ่มตอบเอง ไม่ต้องกดอะไรเพิ่ม

![การ์ดรอคิว](screenshots/05-queue.jpg)

### 2.7 แผงสถิติการทำงาน

แผงด้านขวาอ่านค่าจากเครื่องจริงทุก 2 วินาที (ทุก 1 วินาทีระหว่างกำลังสตรีมคำตอบ) แสดง VRAM, ความร้อน/พลังงานของ GPU, RAM, สถานะคิว, ประวัติคำสั่งล่าสุด (tok/s, TTFT, โทเคน, cache hit, DFlash accept)

- "คำสั่งทั้งหมด" และ "โทเคนสร้างรวม" เป็นยอดสะสมจากตัวนับ `totals` ของ Basalt
- ค่าเฉลี่ย/สูงสุด คิดจากคำสั่งล่าสุดไม่เกิน 12 รายการที่ Basalt เก็บไว้
- เส้นแนวโน้มอุณหภูมิ/พลังงานเก็บในหน้าเว็บ ย้อนหลังสูงสุด 2 นาที

![แผงสถิติ](screenshots/06-stats-panel.jpg)

### 2.8 ธีมมืด/สว่าง และมือถือ

สลับธีมมืด/สว่างได้ (จำค่าไว้ในเบราว์เซอร์) และหน้าเว็บปรับเป็นมุมมองมือถือได้ บนจอกว้างไม่เกิน 1,180px แผงสถิติจะซ่อนไว้ก่อน กดปุ่ม "สถิติการทำงาน" ที่แถบบนเพื่อเปิดดู

![โหมดมืด](screenshots/07-dark-theme.jpg)

![มุมมองมือถือ](screenshots/08-mobile.jpg)

### 2.9 หน้าต่าง "เบื้องหลังระบบ" และ "Public API"

มีสอง modal ในหน้าเว็บ: อธิบายว่าระบบใช้อะไรทำและเส้นทางข้อมูล, และคู่มือ Public API พร้อมตัวอย่างโค้ด cURL / Python / JavaScript / Vision

---

## 3. Workflow / สถาปัตยกรรม

```mermaid
flowchart LR
    B["เบราว์เซอร์"] -->|HTTPS| P["HTTPS reverse proxy"]
    P -->|VPN| S["web/server.py<br/>พอร์ต 8090"]
    S --> Q["InferenceQueue<br/>รัน 2 + รอสูงสุด 12"]
    Q -->|HTTP| X["Basalt<br/>127.0.0.1:8080"]
    X --> G["GPU RTX 5060 Ti 16GB"]
    S -.->|process แยก| E["web/extract_worker.py"]
    S -.->|/health, /metrics| X
    S -.->|nvidia-smi| G
```

ลำดับการทำงานของ 1 คำขอแชท (`/api/chat`):

```mermaid
sequenceDiagram
    participant U as เบราว์เซอร์
    participant S as server.py
    participant Q as คิว
    participant B as Basalt
    U->>S: POST /api/chat
    S->>S: ตรวจ IP, rate limit, ตรวจ messages
    S->>Q: enqueue (ปฏิเสธ 429 ถ้าคิวเต็ม)
    loop ระหว่างรอ
        S-->>U: SSE {queue: {position, waiting}}
    end
    Q-->>S: ถึงคิว
    S-->>U: SSE {queue: {position: 0}}
    S->>B: POST /v1/chat/completions (stream)
    B-->>S: โทเคนทีละก้อน
    S-->>U: ส่งต่อ SSE แบบสด
    S->>Q: release (ปล่อยช่องให้คนถัดไป)
```

หลักการสำคัญ:

- **คิวต้องตรงกับ slot ของ Basalt** — Basalt รัน 2 slot (`--max-running 2`) และคิวเว็บปล่อยพร้อมกัน 2 งาน (`QUEUE_MAX_ACTIVE = 2`) ตามเอกสาร Basalt คำขอที่เกินจำนวน slot จะไปรอคิวในเอนจิน ซึ่งผู้ใช้จะไม่เห็นลำดับ เว็บจึงคุมคิวเองก่อน
- **Basalt ฟังเฉพาะ `127.0.0.1`** ภายนอกเข้าถึงได้ผ่านเว็บเซิร์ฟเวอร์เท่านั้น
- เว็บเซิร์ฟเวอร์ใช้ Python stdlib (`ThreadingHTTPServer`) หน้าเว็บเป็น HTML ไฟล์เดียว ไม่ใช้ CDN

## 4. Config

### 4.1 ฝั่งเว็บ (`web/server.py`)

| ค่า | ค่าที่ตั้ง | ความหมาย |
|---|---|---|
| `--port` | 8090 | พอร์ตเว็บเซิร์ฟเวอร์ (ค่าเริ่มต้น) |
| `BASALT_PORT` | 8080 | พอร์ต Basalt (ฟังที่ 127.0.0.1) |
| `MAX_REQUEST_BYTES` | 25 MB | ขนาดคำขอสูงสุด |
| `MAX_MESSAGES` | 30 | จำนวนข้อความต่อคำขอ |
| `MAX_TOTAL_TEXT_CHARS` | 100,000 | ตัวอักษรรวมต่อคำขอ |
| `MAX_IMAGES_PER_REQUEST` | 3 | รูปต่อคำขอ |
| `MAX_TOKENS_CAP_CHAT` | 16,384 | เพดาน max_tokens ของหน้าเว็บ (`/api/chat`) |
| `MAX_TOKENS_CAP` | 8,192 | เพดาน max_tokens ของ Public API (`/v1`) |
| max_tokens เริ่มต้นถ้าไม่ส่งมา | 4,096 (`/api/chat`) / 2,048 (`/v1`) | |
| temperature | ถูกบีบให้อยู่ใน 0 – 2 (ไม่ส่ง = 0.2) | |
| `ALLOWED_EFFORTS` | `none`, `low`, `high`, `xhigh` | ค่า `reasoning_effort` ที่ส่งต่อให้ Basalt |
| `RATE_LIMIT_MAX_CHAT` | 12 ครั้ง / 60 วินาที / IP | |
| `RATE_LIMIT_MAX_EXTRACT` | 15 ครั้ง / 60 วินาที / IP | |
| `QUEUE_MAX_ACTIVE` | 2 | งานที่รันพร้อมกัน |
| `QUEUE_MAX_WAITING` | 12 | งานที่รอคิวได้สูงสุด |
| `QUEUE_MAX_PER_IP` | 2 | งานต่อ IP (รวมที่รันและที่รอ) |
| `QUEUE_WAIT_TIMEOUT_S` | 300 วินาที | รอคิวนานสุด เกินแล้วยกเลิก |
| `EXTRACT_TIMEOUT_S` | 15 วินาที | เวลาสูงสุดของตัวแกะไฟล์ |

### 4.2 ตัวแกะไฟล์ (`web/extract_worker.py`)

| ค่า | ค่าที่ตั้ง |
|---|---|
| `MAX_RAW_BYTES` | 15 MB ต่อไฟล์ |
| `MAX_DOC_CHARS` | 60,000 ตัวอักษร |
| `MAX_PDF_PAGES` | 50 หน้า |
| `MAX_IMAGE_SIDE` / `MAX_IMAGE_PIXELS` | 1,600 px / 25,000,000 px |
| `MAX_ZIP_ENTRIES` / `MAX_ZIP_UNCOMPRESSED` | 500 รายการ / 50 MB |
| `MAX_XML_BYTES` | 15 MB |

### 4.3 Basalt (`start-winner.ps1`, `start-basalt.ps1`)

| ตัวเลือก | ค่า | ความหมาย |
|---|---|---|
| `max-context` | 32,768 | context ต่อ slot |
| `kv` | `nvfp4` | รูปแบบ KV cache |
| `ple-io` | `ram` | |
| `drafter` | `dflash2` | ตัวร่าง speculative decoding |
| `spec` | 8 | ความยาวร่างต่อรอบ |
| `pool-affinity` | `auto` | |
| `vision` | `dynamic` | เปิดการอ่านรูป |
| `max-running` | 2 | จำนวน slot ที่รันพร้อมกัน |
| host | `127.0.0.1` | ฟังเฉพาะในเครื่อง |

ความหมายของ slot ตามเอกสาร Basalt: `--max-running` กำหนดจำนวน slot ที่รันพร้อมกัน และคำขอที่เกิน slot จะเข้าคิว

### 4.4 เครื่องที่ใช้

| ส่วน | รายละเอียด |
|---|---|
| CPU | Intel Core Ultra 9 285K (24 เธรด) |
| GPU | NVIDIA GeForce RTX 5060 Ti 16GB |
| RAM | 96GB DDR5 |
| OS | Windows 11 Pro |
| โมเดล | Qwen4-35B-A3B NVFP4 (ไฟล์ 32.02 GB) บน Basalt v0.10.0 + DFlash-2 |

## 5. Dependency

- **Basalt v0.10.0** (Windows x64) — เอนจิน inference
- **NVIDIA GPU + ไดรเวอร์** ที่มี `nvidia-smi` (ใช้อ่านอุณหภูมิ/พลังงาน/VRAM)
- **Python 3** — เว็บเซิร์ฟเวอร์ใช้ stdlib ล้วน
- ตัวแกะไฟล์ใช้ไลบรารี: **Pillow** (รูป), **pypdf** (PDF), **openpyxl** (Excel); Word (.docx) อ่านด้วย `zipfile` + XML ของ stdlib
- หน้าเว็บเป็น Vanilla HTML/CSS/JS ไม่มีไลบรารีภายนอกและไม่โหลดจาก CDN
- สำหรับเปิดสู่สาธารณะ: HTTPS reverse proxy + VPN ระหว่าง proxy กับเครื่อง PC (ไม่ต้องเปิดพอร์ตที่เราเตอร์)

ระบบจัดการด้วยสคริปต์ PowerShell: `start-web.ps1` (เปิด Basalt ถ้ายังไม่ทำงาน แล้วเปิดเว็บ), `stop-web.ps1` (ปิดเว็บและ Basalt)

## 6. Usage example

### 6.1 ใช้ผ่านหน้าเว็บ

1. เปิด https://ai101.bcsmethai.com
2. กดโจทย์ตัวอย่างทางซ้าย หรือพิมพ์คำสั่งเอง (แนบไฟล์/รูปได้)
3. เลือกระดับการคิด: `low` เร็วสุด, `high`/`xhigh` คิดละเอียดขึ้นแต่ช้าลง
4. ดูคำตอบสตรีม ถ้าเป็น HTML กด "แสดงผล HTML" แล้ว "เต็มจอ" ได้
5. ถ้าเห็นการ์ดรอคิว แปลว่ามีคนใช้อยู่ ระบบจะเริ่มให้เองเมื่อถึงคิว

### 6.2 ใช้ผ่าน Public API (OpenAI-compatible)

- Base URL: `https://ai101.bcsmethai.com/v1`
- Model: `Qwen4-35B-A3B`
- API Key: ไม่ต้องใช้ (ใส่ `demo` ได้)
- Endpoint: `GET /v1/models`, `POST /v1/chat/completions` (`stream` ไม่ส่งมา = `false`)

```bash
curl https://ai101.bcsmethai.com/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{
    "model": "Qwen4-35B-A3B",
    "messages": [{"role": "user", "content": "สวัสดีครับ แนะนำตัวสั้นๆ"}],
    "max_tokens": 256,
    "temperature": 0.2,
    "reasoning_effort": "low",
    "stream": false
  }'
```

ส่งรูป (Vision) ได้เฉพาะ `data:image/...;base64,...` (jpeg/jpg/png/webp/gif) ไม่เกิน 3 รูปต่อคำขอ:

```json
{
  "messages": [{
    "role": "user",
    "content": [
      {"type": "text", "text": "รูปนี้มีอะไร"},
      {"type": "image_url", "image_url": {"url": "data:image/png;base64,<ข้อมูล base64>"}}
    ]
  }]
}
```

ข้อจำกัดของ Public API:

| ข้อ | ค่า |
|---|---|
| ความถี่ | 12 ครั้ง/นาที/IP (เกิน = HTTP 429) |
| คิว | รอสูงสุด 12 งาน, 2 งานต่อ IP (เต็ม = HTTP 429), รอเกิน 300 วินาที = HTTP 503 |
| `max_tokens` | สูงสุด 8,192 (เริ่มต้น 2,048) |
| role ที่รับ | `system`, `user`, `assistant` เท่านั้น |
| ขนาดคำขอ | ไม่เกิน 25 MB, ข้อความรวมไม่เกิน 100,000 ตัวอักษร, ไม่เกิน 30 ข้อความ |
| CORS | เปิด (`*`) เฉพาะเส้นทาง `/v1/*` |

## 7. ความปลอดภัย

- **ไม่รับการเชื่อมต่อตรงจากภายนอก** — เว็บเซิร์ฟเวอร์รับการเชื่อมต่อเฉพาะจากเครื่องตัวเองและ reverse proxy ที่กำหนดไว้ (ต้นทางอื่นได้ HTTP 403) ผู้ใช้ทั่วไปเข้าผ่านโดเมนสาธารณะเท่านั้น และลิมิตต่างๆ นับตาม IP ของผู้ใช้ที่ proxy ส่งต่อมา
- **Basalt ฟังเฉพาะ `127.0.0.1`** ไม่เปิดสู่เครือข่าย
- **Content-Security-Policy** บนหน้าเว็บ: `default-src 'self'`, `connect-src 'self'`, `form-action 'none'`, `base-uri 'none'`, `frame-ancestors 'none'` ทำให้หน้าเว็บเรียกได้เฉพาะโดเมนตัวเอง
- **Security headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy` ปิดกล้อง/ไมค์/ตำแหน่ง, `X-Robots-Tag: noindex, nofollow`
- **iframe sandbox** — HTML ที่โมเดลสร้างรันใน `sandbox="allow-scripts"` (ไม่ได้รับสิทธิ์เหมือนหน้าหลัก) และ `referrerpolicy="no-referrer"`
- **กัน SSRF** — รูปในคำขอรับเฉพาะ `data:image/*;base64` ปฏิเสธ URL ภายนอกและ `file://`
- **ตรวจ input** — จำกัด role, ชนิด content, จำนวนข้อความ/รูป/ตัวอักษร และขนาดคำขอ
- **แตกไฟล์ใน process แยก** — รัน Python แบบ `-I` ด้วย environment ขั้นต่ำ หมดเวลา 15 วินาที มีการตรวจ ZIP bomb (จำนวนรายการ/ขนาดหลังแตก), Image bomb (จำนวนพิกเซล) และ XXE ใน .docx ไฟล์ปฏิบัติการ (.exe, .dll, .bat ฯลฯ) ถูกปฏิเสธ
- **จำกัดความถี่และคิวต่อ IP** กันคนเดียวยึดเครื่อง

## 8. การทดสอบ

มีชุดทดสอบอัตโนมัติ 14 ข้อ ยิงเข้าเว็บเซิร์ฟเวอร์จริง (ชุดทดสอบอยู่ในซอร์สส่วนตัว)

| ข้อ | ชื่อการทดสอบ |
|---|---|
| 1 | GET / + Security Headers + 20 Presets |
| 2 | GET /api/stats |
| 3 | OPTIONS /v1/chat/completions (CORS) |
| 4 | GET /v1/models |
| 5 | POST /v1/chat/completions (non-stream) |
| 6 | POST /v1/chat/completions (stream) |
| 7 | POST /api/extract (PNG image) |
| 8 | POST /v1/chat/completions (Vision) |
| 9 | POST /api/extract (XLSX Thai) |
| 10 | POST /api/extract (DOCX Thai + table) |
| 11 | POST /api/extract (PDF) |
| 12 | Sandbox 5 Attack Blocks (SSRF http, SSRF file, อัปโหลด .exe, XXE ใน docx, role ต้องห้าม ต้องได้ HTTP 400 ทั้งหมด) |
| 13 | Basalt :8080 Localhost-Only |
| 14 | Local Background Services |

### ผลวัดความเร็ว (วัดจริงเมื่อ 20 ธ.ค. 2026 — จำนวนรอบน้อย ใช้เป็นแนวทาง ไม่ใช่ค่ารับประกัน)

| สถานการณ์ | ผล |
|---|---|
| งานเดี่ยว 900 โทเคน (3 รอบ) | 135.9 – 139.4 tok/s |
| 2 งานพร้อมกัน งานละ 900 โทเคน (3 รอบ) | งานละ 92.1 – 101.4 tok/s, รวม 184.6 – 205.0 tok/s, จบทั้งคู่ใน 8.8 – 9.8 วินาที |
| แบบเดิม 1 slot สำหรับงานเดียวกัน (1 รอบ) | 15.3 วินาที, รวม 117.8 tok/s |
| 4 งานพร้อมกันผ่านคิวเว็บ (รัน 2 + รอ 2) | ครบ 3,600 โทเคนใน 20.2 วินาที (178.2 tok/s) |
| 2 งานพร้อมกัน prompt ยาวราว 12,100 โทเคนต่องาน | ผ่านทั้งคู่ (73.6 และ 96.5 tok/s) |

## 9. Limitation

- รันบน **PC เครื่องเดียว GPU เดียว** ถ้าเครื่องปิด ดับ หรือกำลังบำรุงรักษา เว็บจะหยุดให้บริการ
- รับงานพร้อมกันได้ 2 งาน ที่เหลือรอคิว (สูงสุด 12 งานรอ, รอได้ไม่เกิน 300 วินาที) ช่วงที่มีคนใช้มากต้องรอ
- ความเร็วต่อผู้ใช้ลดลงเมื่อรัน 2 งานพร้อมกัน (ดูผลวัดด้านบน)
- เพดานเอาต์พุต 16,384 โทเคนบนหน้าเว็บ และ 8,192 โทเคนบน Public API; context 32,768 โทเคนต่อ slot
- ไฟล์แนบ: หน้าเว็บจำกัด 18 MB, ตัวแกะไฟล์ 15 MB, PDF อ่านไม่เกิน 50 หน้า, ข้อความจากเอกสารไม่เกิน 60,000 ตัวอักษร, รูปไม่เกิน 3 รูปต่อคำขอ
- Public API ไม่ต้องใช้คีย์ แต่จำกัดความถี่และจำนวนงานในคิวต่อ IP
- โมเดลอาจตอบผิดได้ (โดยเฉพาะภาษี/กฎหมาย/การแพทย์) ควรตรวจสอบก่อนนำไปใช้จริง
- ซอร์สโค้ดยังไม่เผยแพร่ใน repo นี้
