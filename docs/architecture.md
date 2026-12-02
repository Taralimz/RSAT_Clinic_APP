# สถาปัตยกรรม Client-Centric Modular (ร่างเพื่อตรวจ)

สถานะ: **อนุมัติแนวทาง** เจ้าของโครงการเลือกทำ R1–R2 ก่อน M7/M8 และใช้ HN แยกรายสาขา (หัวข้อ 12)

หลักการ: **One Client, One Master Record, Multiple Services, Continuous Care** ผู้รับบริการเป็นแกนกลาง ส่วนบริการแต่ละประเภทเป็น Module ที่จะเปิดหรือปิดก็ได้ เพิ่มใหม่ได้ และเชื่อมกันผ่านทะเบียนผู้รับบริการชุดเดียว

เอกสารนี้ไม่ได้ยกเลิกกฎใน CLAUDE.md กฎเรื่อง site_id, PII แยกตารางและเข้ารหัส, soft delete, audit, Rules engine และการยืนยันผล Lab สองคนยังใช้กับทุก Module

---

## 1. โครงสร้างปัจจุบันเทียบกับเป้าหมาย

| ข้อกำหนด | ปัจจุบัน | สอดคล้อง | ต้องทำ |
| --- | --- | --- | --- |
| ทะเบียนหลักชุดเดียว | `client` + `client_pii` (เข้ารหัส) + `client_site` ผูกข้ามสาขา + `merged_into` + ตรวจเคสซ้ำ 3 ชั้น | ✅ ส่วนใหญ่ | เพิ่มตัวระบุอื่น (HN), สิทธิการรักษา, ความยินยอม และสถานะการดูแลต่อเนื่อง |
| Client ID ไม่เปลี่ยน | `client.id` ไม่เปลี่ยน และ UIC คงเดิมแม้แก้ชื่อ (D33) | ✅ | ระบุชัดว่า `client.id` เป็นตัวระบุหลักภายใน ส่วน UIC/HN เป็นตัวระบุรอง |
| Encounter | `visit` คือการมาหนึ่งครั้ง แต่สถานะคิว (Pre-test → เจาะเลือด → รอผล → Post-test) เป็นขั้นตอนของการตรวจ HIV | ⚠️ บางส่วน | แยกสถานะคิวทั่วไปออกจากขั้นตอนเฉพาะบริการ |
| Service Record | ไม่มี `risk_assessment`, `lab_order` และ `diagnosis` ผูกกับ `visit` ตรง | ❌ | เพิ่ม `service_record` ระหว่าง Encounter กับข้อมูลเฉพาะ Module |
| Service Episode | ไม่มี (`enrollment` ใน design.md เป็นของโครงการวิจัย ไม่ใช่การดูแลต่อเนื่อง) | ❌ | เพิ่ม `service_episode` |
| Service Catalog และเปิดปิด Module | มีเฉพาะแคตตาล็อกการตรวจ (`test_type`) | ❌ | เพิ่ม `service_module` และการเปิดใช้รายสาขา |
| นัดหมายและส่งต่อส่วนกลาง | `appointment` และ `referral` อยู่ระดับ client ดีแล้ว แต่ `referral` ผูกกับ `diagnosis` และสถานะ "เริ่มยาต้าน" เป็นของ HIV | ⚠️ | ให้ระบุ Module ต้นทางและปลายทางได้ รองรับการส่งต่อภายในระหว่าง Module |
| สิทธิ์ระดับ Module | สิทธิ์ตามบทบาทและสาขา (`core/permissions.py`) และตามการมอบหมาย (`client_assignment`) | ⚠️ | เพิ่มมิติ Module และระดับความอ่อนไหวของข้อมูล |
| Module สื่อสารกันแบบไม่ผูกตรง | `followup` ถูกเรียกตรงจาก `visits` และ M5 สร้างงานต่อจากผล Lab โดยตรง | ⚠️ | ใช้ domain event แทนการเรียกข้าม Module |
| Client 360 | หน้า `client_detail` แสดงข้อมูลพื้นฐานและปุ่มเริ่ม Visit | ⚠️ | สร้างหน้าโปรไฟล์ที่แต่ละ Module ส่ง panel มาประกอบ |
| สองช่องทางเข้า | ช่องทาง client-centric มีแล้ว ช่องทาง service-centric มีเฉพาะกระดานคิวและงาน Lab | ⚠️ | เพิ่มหน้าเริ่มต้นของแต่ละ Module |
| ไม่ hard-code ประเภทบริการ | ชุดตรวจ, ตัวเลือก และ KP เป็นค่าตั้งแล้ว | ✅ | ประเภทบริการต้องเป็นข้อมูลตั้งค่าเช่นกัน |
| รายงาน | ยังไม่ทำ (M8) | — | ออกแบบ view ให้แยกนับคน, ครั้ง, รายการบริการ และ episode ได้ตั้งแต่ต้น |

**สรุป:** ไม่ต้องรื้อระบบ ทะเบียนผู้รับบริการ, audit, การกรองสาขา, Rules engine และ Lab ใช้ต่อได้ทั้งหมด ส่วนที่ต้องเพิ่มคือชั้นกลาง 3 ชั้น ได้แก่ Service Catalog, Service Record และ Service Episode แล้วย้ายงานตรวจ HIV/STI ที่มีอยู่ให้เป็น Module แรกที่อยู่บนชั้นนี้

---

## 2. ชั้นของระบบ

```mermaid
flowchart TB
  subgraph M[Service Modules — เปิด/ปิดรายสาขาได้]
    HTS[Testing HIV/STI]:::m
    RA[Risk Assessment]:::m
    PREP[PrEP]:::m
    ART[ART/HIV Care]:::m
    MH[Mental Health]:::m
    OTH[Module ใหม่...]:::m
  end
  subgraph S[Shared Services]
    LAB[Lab + Rules engine]
    APT[นัดหมาย/ติดตาม]
    REF[ส่งต่อ/Linkage]
    CON[ความยินยอม]
    DOC[เอกสาร]
    NOTI[แจ้งเตือน]
    RPT[รายงาน]
  end
  subgraph E[Encounter Engine]
    ENC[Encounter + คิว]
    SR[Service Record]
    EP[Service Episode]
  end
  subgraph C[Core]
    REG[Client Registry + PII]
    SEC[Auth, RBAC, สาขา, Audit]
    CAT[Service Catalog + Master data]
  end
  M --> S
  M --> E
  S --> E
  E --> C
  S --> C
  classDef m fill:#eef,stroke:#88a
```

**ทิศทางการพึ่งพา:** Module เรียก Shared Services, Encounter Engine และ Core ได้ แต่ Core กับ Shared Services ห้าม import Module ใด ๆ และ Module ห้าม import กันเอง ถ้าต้องสื่อสารกันให้ใช้ event (หัวข้อ 5) จะเพิ่มเทสต์ที่ตรวจกฎ import นี้

---

## 3. Data model

### ตารางใหม่และตารางที่แก้

| ตาราง | ชั้น | เก็บอะไร | site_id |
| --- | --- | --- | --- |
| `client` (แก้) | Core | เพิ่ม `insurance_right` (ปัจจุบันอยู่ใน `referral`) | มี (สาขาที่ลงทะเบียน) |
| `client_identifier` (ใหม่) | Core | ตัวระบุรอง: HN, เลขโครงการภายนอก ฯลฯ ประเภทเป็นค่าตั้ง | มี |
| `consent` (ใหม่, รอ Q11) | Shared | ความยินยอมแยกตามวัตถุประสงค์และ Module | มี |
| `service_module` (ใหม่) | Core | แคตตาล็อกบริการ: รหัส, ชื่อ, ชนิด (ครั้งเดียว/ต่อเนื่อง), ระดับความอ่อนไหว, ใช้งานอยู่ | ไม่มี (ค่าตั้งกลาง) |
| `site_service_module` (ใหม่) | Core | Module ที่สาขานี้เปิดใช้ | มี |
| `visit` → Encounter (แก้) | Encounter | สถานะคิวกลายเป็นสถานะทั่วไป: รอ, กำลังรับบริการ, เสร็จ, ออกก่อน | มี |
| `service_record` (ใหม่) | Encounter | บริการ 1 รายการใน Encounter: module, สถานะ, ขั้นตอนปัจจุบัน (`step` ตาม `ModuleSpec.steps`), ผู้ให้บริการ, episode | มี |
| `service_step_event` (ใหม่, R2b) | Encounter | เวลาที่ service record เข้าแต่ละขั้น ใช้แสดงเวลารอบนกระดานคิวและวัดเวลาบริการ | มี |
| `service_episode` (ใหม่) | Encounter | การดูแลต่อเนื่อง: module, เริ่ม, สิ้นสุด, เหตุผลสิ้นสุด, สถานะ (กำลังดูแล, หยุด, กลับเข้ามา) | มี |
| `domain_event` (ใหม่) | Core | event ที่ Module ส่งออก (outbox) เพื่อให้ตัวรับทำงานในทรานแซกชันเดียวกันและตรวจย้อนหลังได้ | มี |
| `risk_assessment`, `lab_order`, `specimen`, `diagnosis`, `treatment` (แก้) | Module/Shared | เพิ่ม `service_record_id` | มีอยู่แล้ว |
| `test_type` (แก้) | Shared (Lab) | เพิ่ม `module` คือ Module ที่การตรวจนี้สังกัด (เช่น HIV → Testing, ซิฟิลิส → STI) | ไม่มี |
| `referral` (แก้) | Shared | เพิ่ม `source_service_record`, `target_module` (ส่งต่อภายใน) หรือ `facility` (ส่งต่อภายนอก) และผลลัพธ์แบบทั่วไปแทน "เริ่มยาต้าน" | มีอยู่แล้ว |
| `appointment` (แก้) | Shared | เพิ่ม `module` และ `episode` (ไม่บังคับ) | มีอยู่แล้ว |

ตารางเฉพาะ Module ยังเป็นตารางเชิงสัมพันธ์ปกติ ไม่ใช้ EAV หรือ JSON ก้อนเดียว ข้อมูลที่ใช้คิดตัวชี้วัดจะได้มีชนิดข้อมูลและ constraint ชัดเจน ส่วนฟอร์มโครงการ (M10, JSONB) ยังใช้กับข้อมูลเสริมเท่านั้น

### ERD แกนกลาง

```mermaid
erDiagram
  CLIENT ||--o| CLIENT_PII : "PII เข้ารหัส"
  CLIENT ||--o{ CLIENT_IDENTIFIER : "HN, ID อื่น"
  CLIENT ||--o{ CLIENT_SITE : "ผูกข้ามสาขา"
  CLIENT ||--o{ CONSENT : ""
  CLIENT ||--o{ ENCOUNTER : "มารับบริการ"
  CLIENT ||--o{ SERVICE_EPISODE : "ดูแลต่อเนื่อง"
  ENCOUNTER ||--o{ SERVICE_RECORD : "บริการในครั้งนั้น"
  SERVICE_MODULE ||--o{ SERVICE_RECORD : ""
  SERVICE_MODULE ||--o{ SERVICE_EPISODE : ""
  SERVICE_MODULE ||--o{ SITE_SERVICE_MODULE : "เปิดใช้รายสาขา"
  SERVICE_EPISODE ||--o{ SERVICE_RECORD : "เชื่อมหลายครั้ง"
  SERVICE_RECORD ||--o{ LAB_ORDER : "Testing/STI"
  SERVICE_RECORD ||--o| RISK_ASSESSMENT : "Risk Assessment"
  SERVICE_RECORD ||--o{ MODULE_RECORD : "ตารางเฉพาะ Module อื่น"
  LAB_ORDER ||--o{ RESULT_SET : ""
  RESULT_SET ||--o| DIAGNOSIS : "Rules engine"
  SERVICE_RECORD ||--o{ REFERRAL : "ต้นทาง"
  SERVICE_MODULE ||--o{ REFERRAL : "ปลายทางภายใน"
  CLIENT ||--o{ APPOINTMENT : ""
  SERVICE_EPISODE ||--o{ APPOINTMENT : ""
```

### การนับ (หัวข้อ 10 ของข้อกำหนด)

| ตัวนับ | นิยาม |
| --- | --- |
| Unique clients | `count(distinct client_id)` โดยใช้ client หลังรวมเคสซ้ำ (`merged_into`) |
| Encounters | จำนวนแถว `visit` ที่ไม่ใช่ "ออกก่อนรับบริการ" |
| Service records | จำนวนแถว `service_record` ที่เสร็จ แยกตาม Module |
| In continuous care | `service_episode` ที่สถานะกำลังดูแล ณ วันที่ตัดยอด |
| Cascade ข้ามบริการ | เชื่อมด้วย `client_id` + ลำดับเวลา หรือ `referral` ภายในที่ปลายทางเปิด episode แล้ว |

รายงานยังใช้ SQL view + Metabase ตามเดิม และใช้รหัสอ้างอิงแทน UIC ตาม D36

---

## 4. สัญญาของ Module

แต่ละ Module เป็น Django app ใน `modules/<code>/` และประกาศตัวเองผ่าน descriptor ตัวเดียว

```python
# modules/prep/module.py (ตัวอย่างโครง)
class PrepModule(ServiceModule):
    code = "prep"                      # ตรงกับ service_module.code
    kind = ServiceModule.CONTINUOUS    # มี episode
    sensitivity = Sensitivity.CLINICAL
    permissions = {...}                # สิทธิ์เฉพาะ Module
    def start(self, service_record): ...          # สร้าง record เฉพาะ Module
    def profile_panel(self, client, viewer): ...  # ส่วนที่แสดงใน Client 360
    def timeline_items(self, client, viewer): ...
    handles = {"referral.created_for:prep": on_referral}
```

- **สิ่งที่ใช้งานแล้วจริง (R2b):** `ModuleSpec` ใน `core/modules.py` มี `code`, `record_permission`, `on_start`, `before_close`, `steps` (ขั้นตามลำดับ), `check_step` (เงื่อนไขก่อนเข้าขั้น), `step_links` (หน้าของแต่ละขั้นบนกระดานคิว), `specimen_step` (ขั้นที่ Lab เก็บตัวอย่าง) และ `steps_after_session` (ขั้นที่ค้างข้ามรอบบริการได้ เช่น รอผล) Core อ่านค่าเหล่านี้ผ่าน registry โดยไม่ import Module
- **ทะเบียน Module:** ตอนเริ่มระบบ `core/modules.py` รวบรวม descriptor ทุกตัว แต่ Module จะใช้งานได้เมื่อมีแถวใน `service_module` ที่ใช้งานอยู่ และสาขาเปิดใช้ใน `site_service_module` ด้วย
- **ไม่สร้างระเบียนเปล่าล่วงหน้า:** `service_record` และ `service_episode` สร้างเมื่อเจ้าหน้าที่กด "เพิ่มบริการ" เท่านั้น
- **ฟอร์มและกฎ:** ใช้ Rules engine และ SurveyJS (M10) ที่มีอยู่ โดยผูกกับ Module แทนจุดบริการตายตัว

## 5. การสื่อสารระหว่าง Module

Module ส่ง event ผ่าน `core.events.publish(...)` ซึ่งบันทึกลง `domain_event` และเรียกตัวรับที่ลงทะเบียนไว้ในทรานแซกชันเดียวกัน ถ้าตัวรับล้ม ทั้งงานจะ rollback ไม่มีงานครึ่ง ๆ กลาง ๆ

| Event | ผู้ส่ง | ผู้รับ (ตัวอย่าง) |
| --- | --- | --- |
| `diagnosis.confirmed` | Lab | Testing Module แสดงผลรอแจ้ง |
| `result.notified` | Testing | Shared follow-up สร้างนัดและส่งต่อตาม `result_follow_up` (ย้ายจากการเรียกตรงใน M5) |
| `referral.created` (target = prep) | Referral | PrEP Module แสดงในรายการรอเริ่ม |
| `episode.started` | PrEP/ART | Referral ปิดการส่งต่อภายในเป็น "สำเร็จ" โดยอัตโนมัติ |
| `encounter.closed` | Encounter | Module ตรวจว่ามี service record ค้างหรือไม่ |

ไม่ใช้ message broker ภายนอกในระยะนี้ เพราะทำงานใน process เดียวกันกับ PostgreSQL พอ ภายหลังส่ง `domain_event` ออกไปยังระบบภายนอกได้

## 6. สิทธิ์

ขยาย `core/permissions.py` ให้ครบ 7 มิติตามข้อกำหนด โดยไม่ทิ้งโครงเดิม

| มิติ | วิธี |
| --- | --- |
| Organization / Site | ใช้ `UserSite` และ `SiteScopedModel` เดิม (ระบบมีองค์กรเดียว จึงยังไม่ทำตารางองค์กร) |
| Role | ใช้ `ROLE_PERMISSIONS` เดิม |
| Service Module | สิทธิ์ใหม่อยู่ในรูป `<module>.<action>` เช่น `prep.record` บทบาทได้สิทธิ์ราย Module และ Module ที่สาขาไม่เปิดใช้จะไม่มีสิทธิ์ใดเลย |
| Data sensitivity | `service_module.sensitivity` (ทั่วไป, คลินิก, อ่อนไหวสูง เช่น Mental Health) ใช้ควบคุมว่า panel และ timeline ใดแสดงต่อบทบาทใด |
| Access scope | ระดับ FULL / ASSIGNED เดิม |
| Authorized care relationship | ขยาย `client_assignment` ให้ระบุ Module ได้ หรือดูจากการเป็นผู้ให้บริการใน episode ที่กำลังดำเนินอยู่ |
| Field | PII ยังต้องเปิดดูผ่าน `reveal_pii` และบันทึก audit ส่วนฟิลด์อ่อนไหวเฉพาะ Module ใช้ `audit_sensitive_fields` และ serializer ตามสิทธิ์ |

หน้า Client 360 เรียก `panel()` ของแต่ละ Module พร้อมผู้ดูเสมอ Module ที่ผู้ใช้ไม่มีสิทธิ์จะไม่ส่งข้อมูลออกมาเลย ไม่ใช่ส่งมาแล้วซ่อนด้วย template

## 7. Interface และ API

- **ภายใน:** ฟังก์ชันใน `services.py` ของแต่ละ app คือ interface หลัก ตรวจสิทธิ์และกฎในชั้นนี้ ทั้งหน้า Django template, REST API และ Frontend ใหม่เรียกชั้นนี้ชั้นเดียว
- **ภายนอก (API-first):** เพิ่ม REST API (Django REST Framework) ที่ `/api/v1/` ซึ่งเรียก service layer ตัวเดียวกัน เริ่มจากอ่านข้อมูลสำหรับการเชื่อมต่อ (หัวข้อ 11 ของ design.md) ทุก endpoint ต้องผ่านสิทธิ์, การกรองสาขา และ audit แบบเดียวกับหน้าเว็บ
- **Frontend ใหม่ (D91):** Next.js + TypeScript ใน `frontend/` เรียก `/api/v1/` ผ่าน reverse proxy โดเมนเดียวกัน จึงใช้ session cookie, CSRF และ 2FA ของ Django ได้ตรง ๆ ปิด CORS หน้าเข้าระบบและ 2FA ยังเป็นของ Django ย้ายหน้าทีละหน้า หน้าเดิมใช้ต่อจนหน้าใหม่แทนได้ครบ
- **ระบบภายนอก (F4):** ช่องทาง `/api/ext/v1/` แยกต่างหาก ใช้ API key ต่อระบบ จำกัดขอบเขตและสาขา audit ทุก request ไม่ใช้ session ของคน

```text
เบราว์เซอร์ ─► reverse proxy (โดเมนเดียว)
               ├─ /app/*     ─► Next.js (frontend/)
               ├─ /api/v1/*  ─► Django REST Framework ─► service layer
               └─ อื่น ๆ      ─► Django (เข้าระบบ, 2FA, หน้าเดิมระหว่างย้าย)
ระบบภายนอก ─► /api/ext/v1/* (API key)
```

| ขั้น | งาน |
| --- | --- |
| F0 | เอกสาร: CLAUDE.md, ข้อนี้, D91 |
| F1 | DRF + `/api/v1/` ชุดแรก (ผู้ใช้/สาขา, ผู้รับบริการ, โปรไฟล์, คิว, รอบบริการ), OpenAPI, เทสต์สิทธิ์และสาขา (เสร็จแล้ว) |
| F2 | `frontend/` Next.js: กระดานคิว, ค้นหาและโปรไฟล์ผู้รับบริการ, ลงทะเบียน, รอบบริการและปิดรอบ (เสร็จแล้ว) |
| F3 | ย้ายหน้าที่เหลือ แล้วลบ template ที่ถูกแทน |
| F4 | `/api/ext/v1/` สำหรับระบบภายนอก (LINE, สปสช./NAP) และ webhook จาก `domain_event` |

## 8. Client 360 และช่องทางเข้า

**หน้าโปรไฟล์** `/clients/<id>/` ประกอบด้วย:

1. ภาพรวมและการแจ้งเตือน (ผลค้างแจ้ง, ขาดนัด, ส่งต่อเกินเกณฑ์, ความยินยอมหมดอายุ)
2. ข้อมูลผู้รับบริการ (PII ซ่อนไว้ กดเปิดดูแล้วบันทึก audit)
3. บริการที่กำลังดำเนินการ (episode ที่ยังดูแลอยู่) / บริการที่สิ้นสุดแล้ว
4. Timeline รวม: Encounter, Service Record, นัด, ส่งต่อ (แต่ละ Module ส่งรายการของตัวเองมาประกอบ)
5. นัดหมาย, ส่งต่อ, เอกสารและความยินยอม
6. ปุ่ม **New Encounter** และ **Add Service** (แสดงเฉพาะ Module ที่สาขาเปิดใช้และผู้ใช้มีสิทธิ์)

**สองช่องทางเข้า:**

- Client-centric: ค้นหา → โปรไฟล์ → เพิ่มบริการ
- Service-centric: เมนู Module → รายการงานของ Module → ค้นหาหรือลงทะเบียน → บันทึก

ทั้งสองช่องทางเรียกบริการเดียวกันคือ `visits.encounter.add_service(encounter_id, module_code)`

**สิ่งที่ทำแล้วใน R3:**
- `client360/` (ชั้น Shared) ประกอบหน้าโปรไฟล์ด้วย `build_profile(client_id, site)` จากทะเบียน, Encounter Engine, นัด, ส่งต่อ และ hook `panel` / `timeline` ของแต่ละ Module ใน `ModuleSpec`
- แสดงเฉพาะข้อมูลของสาขาที่กำลังทำงาน (D76) Module ที่ผู้ดูไม่มีสิทธิ์จะไม่ถูกเรียกเลย (D77)
- Add Service ต้องมี Encounter ที่ยังไม่จบที่สาขานี้ เพราะการเริ่ม Encounter ต้องเลือกรอบบริการและที่มาของเคส ฟอร์ม "เริ่ม Visit" จึงให้เลือกบริการแรกได้ในขั้นเดียว (D78)
- ช่องทาง service-centric คือ `/services/<code>/` และเมนูแสดงเฉพาะ Module ที่ผู้ใช้มีสิทธิ์ในสาขาปัจจุบัน (D79)
- ยังไม่ทำ: เอกสารและความยินยอม (รอ Q11), ข้อมูลข้ามสาขาแบบมี audit

## 9. โครงสร้างโฟลเดอร์

```text
core/            Auth, สิทธิ์, สาขา, audit, ค่าตั้ง, ทะเบียน Module, events
clients/         Client Registry, PII, เคสซ้ำ, ตัวระบุ, Client 360
visits/          Encounter Engine: Encounter (ตาราง visit), คิว, Service Record, Episode
lab/             Shared: แคตตาล็อกการตรวจ, ตัวอย่าง, ผล, การแปลผล
followup/        Shared: นัดหมาย, ส่งต่อ/Linkage, ติดตาม
consent/         Shared (ใหม่)
documents/       Shared (ใหม่)
rules/           Rules engine
modules/
  testing/       HIV/STI Testing: Pre/Post-test, การแจ้งผล (ย้ายจาก visits และ followup)
  risk/          Risk Assessment
  prep/ ...      Module ใหม่
reports/         SQL views
api/             REST v1
```

ใช้วิธีย้ายแบบค่อยเป็นค่อยไป ชื่อ app เดิม (`visits`, `lab`, `followup`) และชื่อตารางยังคงอยู่ ไม่เปลี่ยนชื่อเพื่อความสวยงามอย่างเดียว เพราะ migration ของ Django จะเสี่ยงโดยไม่จำเป็น app ที่สร้างใหม่ทั้งหมดจะใช้โครงนี้

## 10. ลำดับงาน

| ระยะ | งาน | ผลต่อของที่มีอยู่ |
| --- | --- | --- |
| **R0** | อนุมัติเอกสารนี้ และอัปเดต CLAUDE.md กับ design.md ให้ขอบเขตเป็น Community Health Service Platform | — |
| | **สถานะ (2 ธ.ค. 2026):** R0–R5 เสร็จแล้ว R6 ทำหลัง MVP (A1) | |
| **R1 แกน** | `service_module`, `site_service_module`, `service_record`, `service_episode`, `core/modules.py`, `core/events.py`, เทสต์กฎ import | เพิ่มตาราง ไม่แก้ของเดิม |
| **R2a ย้าย Testing** | Module `modules/testing` (Pre-test, การแจ้งผล, หน้า Pre/Post-test) เพิ่ม `service_record` ใน `lab_order` และ `risk_assessment` พร้อม backfill งานต่อ M5 สร้างผ่าน event `testing.first_notification` การปิด Encounter ถาม Module ผ่าน hook `before_close` | เสร็จแล้ว เทสต์เดิมผ่านทั้งหมด |
| **R2b คิวทั่วไป** | เปลี่ยนสถานะ Encounter เป็นสถานะทั่วไป (รอ, กำลังรับบริการ, เสร็จ, ออกก่อน) และย้ายขั้น Pre-test → เจาะเลือด → รอผล → Post-test ไปเป็นขั้นของ service record `testing` ปรับกระดานคิวและงาน Lab ย้ายตาราง `result_notification` ไปอยู่ใน Module | เสร็จแล้ว กระดานคิวแบ่งคอลัมน์ตามขั้นของแต่ละ Module (D73) ข้อมูลเดิมแปลงด้วย visits 0010 ซึ่งย้อนกลับได้ |
| **R3 Client 360** | หน้าโปรไฟล์, Timeline, Add Service, ช่องทาง service-centric | เสร็จแล้ว (D76–D79) แทนหน้า `client_detail` เดิม |
| **R4a ตัวระบุและสิทธิ** | `client_identifier` (HN รายสาขา, เข้ารหัส), สิทธิการรักษาย้ายไปไว้ที่ client | เสร็จแล้ว (D80, D81) |
| **R4b ส่งต่อทั่วไป** | ส่งต่อภายนอกและภายใน (ไป Module อื่น) ผูกกับ service record ต้นทาง ปิดอัตโนมัติเมื่อปลายทางเริ่มบริการ | เสร็จแล้ว (D82) |
| **R4c นัดหมาย (M7)** | นัดผูก Module/Episode, รายการงานประจำวัน, บันทึกการติดตาม | เสร็จแล้ว (D83) |
| **R5 รายงาน** | M8 บน view ที่นับคน, ครั้ง, รายการ และ episode | เสร็จแล้ว (D84–D87) |
| **R6 Module ใหม่** | Module ต่อเนื่องตัวแรก (เสนอ PrEP) เพื่อพิสูจน์ว่า episode, ส่งต่อภายใน และ cascade ทำงาน | — |
| ภายหลัง | API v1, ความยินยอม (Q11), เอกสาร, Module อื่น | — |

## 11. Migration, ความเข้ากันได้ย้อนหลัง และเทสต์

- **Migration แบบ expand → backfill → contract:** เพิ่มคอลัมน์ให้เป็น null ได้ก่อน แล้ว backfill ด้วย data migration (Visit เดิม 1 ครั้งได้ service record `testing` 1 รายการ) ตรวจครบแล้วจึงตั้ง NOT NULL แต่ละขั้นอยู่ใน migration แยกกันและย้อนกลับได้
- **ทะเบียนและ audit เดิมไม่เปลี่ยน:** `client.id` และ UIC เหมือนเดิม การ backfill เขียนผ่าน ORM จึงมี audit log
- **trigger append-only เดิม** (`result_notification`, `referral_event`, ผล Lab) ยังคงอยู่ ถ้าต้องเพิ่มคอลัมน์ในตารางที่ล็อกไว้ ต้องปลดและใส่ trigger ใหม่ใน migration เดียวกัน
- **เทสต์ที่ต้องเพิ่ม:** กฎ import ระหว่าง Module, Module ที่ปิดแล้วต้องไม่เห็นและไม่มีสิทธิ์, Client 360 แสดงตามสิทธิ์, การนับคน/ครั้ง/รายการ/episode (ตามกฎ "เทสต์การคำนวณตัวชี้วัด"), การส่งต่อภายในปิดเองเมื่อ episode เริ่ม และ data migration บนชุดข้อมูลสมมติ
- ACTSE migration (design.md หัวข้อ 12) จะ map ข้อมูลเดิมเข้า Encounter + Service Record `testing`

## 12. เรื่องที่ต้องตัดสินใจ

| # | เรื่อง | ข้อเสนอ |
| --- | --- | --- |
| A1 | ขอบเขตและเวลา | **ตัดสินแล้ว:** ทำ R1–R2 ก่อน M7/M8 ส่วน Module ใหม่ (R6) ทำหลัง MVP |
| A2 | HN | **ตัดสินแล้ว:** แยกรายสาขา `client_identifier` มี site_id และ unique ต่อ (ประเภท, สาขา, ค่า) ผู้รับบริการหนึ่งคนมี HN ได้หลายสาขา |
| A3 | Module ต่อเนื่องตัวแรก | PrEP (เชื่อมกับ HIV Testing ชัดที่สุด) |
| A4 | API v1 | ทำหลัง MVP เมื่อมีระบบที่ต้องเชื่อมจริง |
| A5 | ข้อมูล Mental Health / Gender affirming care ใครเห็นได้ | ต้องให้ DPO และทีมหน้างานกำหนด ก่อนเปิด Module ระดับอ่อนไหวสูง |
