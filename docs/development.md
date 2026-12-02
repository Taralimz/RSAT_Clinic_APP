# คู่มือการพัฒนา

## เริ่มใช้งาน

ต้องมี Docker Desktop และไฟล์ `.env` ซึ่งคัดลอกจาก `.env.example` แล้วเปลี่ยนค่าลับทุกตัว ห้าม commit `.env`

```sh
docker compose up --build
```

ตรวจสถานะระบบที่ http://localhost:8000/healthz

## สร้างผู้ดูแลคนแรก

```sh
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py bootstrap_admin --username <ชื่อผู้ใช้> --site-code <รหัส> --site-name <ชื่อสาขา>
```

คำสั่งนี้แสดงรหัสผ่านชั่วคราวครั้งเดียว และรันได้ครั้งเดียวต่อฐานข้อมูล จากนั้นเข้า http://localhost:8000/login/ เปลี่ยนรหัสผ่าน และตั้ง 2FA

## คำสั่งที่ใช้บ่อย

```sh
docker compose run --rm web pytest
docker compose run --rm web python manage.py migrate
docker compose run --rm web python manage.py makemigrations --check --dry-run
docker compose run --rm -e DJANGO_DEBUG=false web python manage.py check --deploy
```

เทสต์รันกับ PostgreSQL จริงใน Docker

## โครงสร้างโปรเจกต์

| ตำแหน่ง | หน้าที่ |
| --- | --- |
| `config/` | ค่าตั้งและ URL ของ Django |
| `core/base.py` | abstract model สำหรับ audit, soft delete และการกรองสาขา |
| `core/models.py` | `User`, `Site`, `Role`, `UserSite`, `AuditLog` |
| `core/context.py` | ผู้กระทำและขอบเขตสาขาของคำขอปัจจุบัน |
| `core/middleware.py` | ตั้งผู้กระทำ, IP และขอบเขตสาขาจากผู้ใช้ที่ล็อกอิน |
| `core/audit.py` | เขียน audit log ใช้ `log_access` ทุกครั้งที่เปิดดู PII |
| `core/permissions.py` | ตารางสิทธิ์และการตรวจสิทธิ์ตามสาขา |
| `core/auth.py`, `core/auth_views.py` | ล็อกบัญชี, audit การ login, 2FA และรีเซ็ต 2FA |
| `core/staff.py`, `core/admin_views.py` | จัดการเจ้าหน้าที่และสาขา |
| `core/current_site.py` | สาขาที่ผู้ใช้กำลังทำงาน (`site_required`) |
| `clients/forms.py`, `clients/views.py` | หน้ารายการ (ค้นด้วย UIC หรือ HN), ลงทะเบียน, เปิดดู PII, บันทึก HN และสิทธิการรักษา |
| `visits/` | รอบบริการ, Encounter (Visit) สถานะทั่วไป (`visit_event`), Encounter Engine (`encounter.py`: เพิ่มบริการ, เลื่อนขั้น, episode, `service_step_event`) และกระดานคิว |
| `lab/models.py` | แคตตาล็อก (`test_type`, `assay`, `assay_option`, `test_kit`), `specimen`, `lab_order`, `result_set`, `result_value`, `diagnosis` |
| `lab/workflow.py` | เก็บตัวอย่าง, รายงานผล, ยืนยันผลสองคน, แปลผล และแก้ผล |
| `lab/services.py` | จัดการแคตตาล็อก (Super admin) |
| `followup/` | งานต่ออัตโนมัติ, `referral`, `appointment`, `treatment` และประเภทนัด |
| `core/modules.py` | ทะเบียน Service Module (`ModuleSpec`), แคตตาล็อก `service_module` และการเปิดใช้รายสาขา |
| `core/events.py` | Domain event ระหว่าง Module (`domain_event` บันทึกได้อย่างเดียว payload มีเฉพาะ id) |
| `visits/encounter.py` | Encounter Engine: `service_record`, `service_episode`, เพิ่ม/จบ/ยกเลิกบริการ |
| `modules/` | Service Module แต่ละตัว ห้าม import กันเอง (ดู docs/architecture.md) |
| `client360/` | หน้าโปรไฟล์ Client 360 (`build_profile`) และ Add Service ไม่มีตารางของตัวเอง เรียก Module ผ่าน hook `panel`/`timeline` ใน registry เท่านั้น |
| `core/audit_views.py` | หน้าดู Audit log (`/audit/`) ขอบเขตตามสาขาและสิทธิ์ `system.manage` (D88) |
| `static/`, `core/templatetags/ui.py` | UI กลาง (D89): CSS, JS เสริม (ยืนยันก่อนกด, กันกดซ้ำ, พิมพ์), filter `badge`, `thdate`, `waited`, `long_wait` และ tag `navlink` หน้าใหม่ควรใช้ page-head + card และ `thdate` แทน `date` |
| `frontend/` | Frontend ใหม่ Next.js + TypeScript (D91) ที่ `/app` วิธีรันและกติกาอยู่ใน `frontend/README.md` |
| `api/` | REST API v1 (D91): `auth.py` (session + ผ่าน 2FA), `core.py` (error, สาขาปัจจุบัน), `views.py`, `urls.py` เอกสารที่ `docs/api.md` และ `/api/v1/docs/` |
| `reports/` | M8 รายงาน: ค่าตั้ง (`report_result_class`, `test_type.report_group`), view ใน schema `reporting` (migration 0003), ตัวชี้วัด (`indicators.py`), ภาพรวมวันนี้ (`dashboard.py`) และคำสั่ง `create_report_user` สำหรับ Metabase ถ้าแก้คอลัมน์ที่ view ใช้ ต้องสร้าง view ใหม่ใน migration เดียวกัน |
| `modules/testing/` | Module ตรวจ HIV/STI: ขั้นและเงื่อนไขเลื่อนขั้น (`flow.py`), Pre-test (`pretest.py`), การแจ้งผล (`models.py` ตาราง `result_notification`, `notification.py`) และ hook ปิด Encounter, หน้า Pre/Post-test และส่วนในหน้า Client 360 (`profile.py`) |
| `followup/appointments.py` | M7 นัดหมาย (R4c): สร้าง, มาตามนัด/ขาดนัด/ยกเลิก/เลื่อน, บันทึกการติดตาม (`appointment_contact`), รายการงานประจำวัน และปิดนัดเองเมื่อมารับบริการ |
| `followup/linkage.py` | M6 และ R4b ส่งต่อภายนอกและภายใน (`create_referral`, ปิดเองเมื่อ Module ปลายทางเริ่มบริการ): สถานะ (`referral_event`), ปลายทาง (`referral_facility`), จำนวนวันถึงเริ่มยา, เกณฑ์เตือน และสิทธิ์ตามการมอบหมาย |
| `core/settings_views.py` | หน้าจัดการตัวเลือกและแคตตาล็อกการตรวจ |
| `templates/` | หน้าจอ Django |
| `rules/logic.py` | ตัวประมวลผลกฎรูปแบบ JsonLogic แบบเข้มงวด |
| `rules/models.py` | `Rule`, `RuleVersion` และขั้นตอนอนุมัติกฎ |
| `rules/services.py` | `evaluate_rule` สำหรับรันกฎเวอร์ชันที่ใช้งานอยู่ |
| `core/crypto.py`, `core/fields.py` | การเข้ารหัสระดับฟิลด์และ keyed hash |
| `clients/uic.py` | สร้างและตรวจรูปแบบ UIC |
| `clients/models.py` | `Client` (รวมสิทธิการรักษา), `ClientPII`, `ClientSite`, `ClientIdentifier` (HN เข้ารหัส), `ClientAssignment` |
| `clients/services.py` | ลงทะเบียน, ตรวจเคสซ้ำ, ผูกเคสข้ามสาขา และ `reveal_pii` |
| `tests/` | ชุดทดสอบ pytest |
| `tests/sample/` | ตารางบริการตัวอย่างสำหรับเทสต์เท่านั้น ไม่ถูกติดตั้งในระบบจริง |
| `docs/design.md` | เอกสารออกแบบ |
| `docs/decisions.md` | ข้อตกลงและเรื่องที่รอยืนยัน |

## กฎการเขียนตารางใหม่

- ตารางข้อมูลบริการต้องสืบทอด `SiteScopedModel` เทสต์จะล้มถ้าตารางใหม่ไม่ได้สืบทอดและไม่อยู่ในรายการยกเว้น
- การเรียก query นอกคำขอ เช่น งานเบื้องหลัง ต้องอยู่ใน `site_scope(...)` ไม่เช่นนั้นจะเกิด `SiteScopeRequired`
- ห้ามใช้ raw SQL หรือ `_base_manager` อ่านข้อมูลบริการ เพราะข้ามการกรองสาขา
- `update()`, `bulk_create()` และ `bulk_update()` ถูกบล็อกเพราะข้าม audit ให้ save ทีละรายการ
- ฟิลด์ที่ห้ามเก็บค่าใน audit log ต้องใส่ใน `audit_sensitive_fields`

## การตรวจสิทธิ์

- ตรวจใน service ด้วย `require_site_permission` หรือ `site_levels` ไม่ใช่ตรวจแค่ใน view หรือ template
- สิทธิ์ใหม่ต้องเพิ่มใน `core/permissions.py` และ docs/permissions.md พร้อมกัน
- ผู้ใช้ใหม่ทุกคนต้องตั้ง 2FA เมื่อเข้าระบบครั้งแรก

## การจัดการ PII

- ฟิลด์ใน `ClientPII` อ่านออกมาเป็น `Sealed` ใช้ `reveal_pii` เท่านั้นเพื่อถอดรหัส เพราะบันทึก audit ก่อนคืนค่า
- ฟิลด์เข้ารหัสใหม่ต้องอยู่ใน `audit_sensitive_fields` เทสต์จะล้มถ้าลืม
- manager `all_sites` ข้ามการกรองสาขา ใช้ได้เฉพาะใน `clients/services.py`
- ต้องเรียก `find_matches` และให้เจ้าหน้าที่ยืนยันก่อน `register_client` ห้ามรวมเคสอัตโนมัติจาก UIC

## การใช้ Rules engine

- เรียก `evaluate_rule(code, facts)` และเก็บ `rule_version_id` คู่กับผลที่บันทึกทุกครั้ง
- ส่งเฉพาะผลที่มีจริงใน `facts` ถ้าไม่มีผลการตรวจ ห้ามใส่ค่าเดาหรือค่าเริ่มต้น
- `RuleError` ทุกชนิดหมายถึงยังออกผลไม่ได้ ห้ามจับแล้วแทนด้วยผลใดผลหนึ่ง
- ตัวดำเนินการที่รองรับ: `var`, `if`, `and`, `or`, `!`, `==`, `!=`, `<`, `<=`, `>`, `>=`, `in`, `+`, `-`, `*`
- ยังไม่รองรับการคำนวณวันที่ เช่น วันสิ้นสุด Window ต้องเพิ่มก่อนทำ M3
- กฎจริงต้องไม่ถูกใส่ใน migration หรือ fixture ให้สร้างและอนุมัติผ่านขั้นตอนของระบบ

## ข้อกำหนดเมื่อ deploy

- ค่าลับต้องมาจาก environment ระบบจะไม่เริ่มทำงานถ้าไม่มี `DJANGO_SECRET_KEY` หรือค่าฐานข้อมูล
- `DJANGO_DEBUG` เป็น false เมื่อไม่ได้ตั้งค่า และเปิดการบังคับ HTTPS, secure cookies และ HSTS
- ต้องวางหลัง reverse proxy ที่เขียนทับ `X-Forwarded-Proto` เสมอ เพราะ Django เชื่อ header นี้
- ตาราง `otp_totp_totpdevice` เก็บ secret ของ 2FA และ `otp_static_statictoken` เก็บรหัสสำรองแบบไม่เข้ารหัส ต้องจำกัดการเข้าถึงฐานข้อมูลและไฟล์สำรอง
- `PII_ENCRYPTION_KEYS` และ `PII_HASH_KEY` ต้องสำรองแยกจากสำรองฐานข้อมูล ถ้ากุญแจหาย PII จะกู้ไม่ได้
- การเปลี่ยนกุญแจเข้ารหัส: ใส่กุญแจใหม่ไว้หน้าสุดและคงกุญแจเก่าไว้ ส่วนการเปลี่ยน `PII_HASH_KEY` ต้องคำนวณ hash ใหม่ทั้งหมด ไม่เช่นนั้นการตรวจเคสซ้ำจะหาเคสเดิมไม่เจอ
- ตั้ง `AUDIT_TRUSTED_PROXY_COUNT` ตามจำนวน proxy จริง ไม่เช่นนั้น audit log จะบันทึก IP ของ proxy
- DB user ของแอปต้องไม่เป็นเจ้าของตาราง `audit_log` และไม่มีสิทธิ์ TRUNCATE เพราะ trigger กันได้เฉพาะ UPDATE และ DELETE รายแถว
- ก่อนส่งโดเมนเข้า HSTS preload list ต้องแน่ใจว่าทุก subdomain รองรับ HTTPS เพราะถอนออกได้ช้า
