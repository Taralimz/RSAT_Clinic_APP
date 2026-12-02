# REST API v1

สถานะ: **F1 ชุดแรก** (D91) · เอกสารแบบโต้ตอบที่ `/api/v1/docs/` และ schema OpenAPI ที่ `/api/v1/schema/` (ต้องเข้าระบบแล้ว)

## หลักการ

- อยู่โดเมนเดียวกับหน้าเว็บ ใช้ session cookie ของ Django การเข้าระบบและ 2FA ทำที่หน้า `/login/` เดิม
- ทุก request ต้องเป็นผู้ใช้ที่ผ่าน 2FA แล้วและไม่ได้ถือรหัสผ่านชั่วคราว ถ้ายังไม่ผ่าน ตอบ `401` พร้อม `code` เป็น `two_factor_required` หรือ `password_change_required`
- คำขอที่เปลี่ยนข้อมูล (POST) ต้องส่ง CSRF token ใน header `X-CSRFToken` ขอ token ได้จาก `GET /api/v1/csrf/`
- ส่งและรับเป็น JSON ไม่เปิด CORS
- ทุก endpoint เรียก service layer เดิม จึงตรวจสิทธิ์ สาขา และบันทึก audit แบบเดียวกับหน้าเว็บ
- ไม่มี endpoint ใดส่งชื่อ เลขบัตร เบอร์ LINE ที่อยู่ หรือ HN ออกมา ข้อมูลเหล่านี้เปิดดูได้ที่หน้าเปิดดู PII ซึ่งบันทึก audit เท่านั้น

## รูปแบบ error

| สถานะ | ความหมาย | ตัวอย่างเนื้อหา |
| --- | --- | --- |
| 400 | ผิดกฎของงาน ข้อความภาษาไทยแสดงให้ผู้ใช้ได้เลย | `{"detail": "ต้องบันทึก Pre-test ...", "code": "rule"}` |
| 400 | ฟอร์มไม่ถูกต้อง | `{"detail": "...", "errors": {"field": ["..."]}}` |
| 401 | ยังไม่เข้าระบบ หรือยังไม่ผ่าน 2FA | `{"detail": "...", "code": "two_factor_required"}` |
| 403 | ไม่มีสิทธิ์ หรือไม่มี CSRF token | `{"detail": "ไม่มีสิทธิ์ทำรายการนี้"}` |
| 404 | ไม่พบ หรือเป็นข้อมูลของสาขาอื่น | `{"detail": "ไม่พบข้อมูล"}` |
| 409 | ยังไม่ได้เลือกสาขา หรือพบเคสที่อาจซ้ำ | `{"code": "site_not_selected"}` / `{"code": "possible_duplicates", "matches": [...]}` |

## Endpoint

| Method | Path | ใช้ทำอะไร |
| --- | --- | --- |
| GET | `csrf/` | ตั้ง cookie และคืน CSRF token |
| GET | `me/` | ผู้ใช้ สาขาปัจจุบัน สาขาที่เข้าได้ และเมนูตามสิทธิ์ |
| POST | `me/site/` | เลือกสาขา `{"site": id}` |
| GET | `options/?group=kp` | ตัวเลือกที่ใช้งานอยู่ของกลุ่ม |
| GET | `clients/?q=` | ค้นหาด้วย UIC (ต้นคำ) หรือ HN ของสาขา แบ่งหน้า 50 รายการ |
| POST | `clients/` | ลงทะเบียน ใช้ฟิลด์เดียวกับฟอร์มเว็บ ถ้าพบเคสที่อาจซ้ำตอบ 409 แล้วส่งใหม่พร้อม `confirm_distinct: true` และ `distinct: [ids]` หรือ `same_client: id` |
| GET | `clients/{id}/` | โปรไฟล์ Client 360 ของสาขาปัจจุบัน (`start_visit.default_session` คือจุดของผู้ใช้) |
| POST | `clients/{id}/visits/` | เริ่ม Visit `{"session", "source", "source_detail", "module"}` |
| POST | `clients/{id}/services/` | เพิ่มบริการใน Visit ที่ยังไม่จบ `{"module"}` (สิทธิ์ของ Module) |
| GET | `queue/?point=` | กระดานคิวของจุดบริการ (D94) `point` เป็น id รอบหรือ `all` ถ้าไม่ส่งใช้จุดที่เลือกไว้หรือจุดที่ประจำอยู่ ตอบ `point`, `points` (จุดที่เปิดวันนี้ จำนวนคิว เจ้าหน้าที่ และ `mine`), `carried_over`, คอลัมน์และรายการ |
| POST | `queue/point/` | จำจุดที่ทำงานอยู่ `{"point": id|"all"}` เก็บใน session ฝั่งเซิร์ฟเวอร์ |
| POST | `visits/{id}/services/` | เริ่มบริการจากคิว `{"module"}` |
| POST | `visits/{id}/move/` | จบ Visit หรือออกก่อน `{"to": "done"|"left", "pending_results_note"}` |
| POST | `service-records/{id}/step/` | เลื่อนขั้นบริการ `{"to": step}` |
| GET / POST | `sessions/` | รอบของวันนี้ เจ้าหน้าที่ประจำรอบ / เปิดรอบ `{"kind", "location_name", "latitude", "longitude", "staff": [ids]}` |
| GET | `sessions/{id}/summary/` | สรุปก่อนปิดรอบ |
| POST | `sessions/{id}/close/` | ปิดรอบ |
| POST | `sessions/{id}/duty/` | เพิ่มหรือถอดเจ้าหน้าที่ `{"user": id, "action": "add"|"end"}` |

## ขั้นต่อไป

F2 ทำหน้า Frontend ใหม่บน endpoint ชุดนี้ F3 เพิ่ม endpoint ของหน้าที่เหลือ (Lab, Pre/Post-test, นัด, ส่งต่อ, รายงาน, ตั้งค่า) F4 ช่องทาง `/api/ext/v1/` สำหรับระบบภายนอกด้วย API key
