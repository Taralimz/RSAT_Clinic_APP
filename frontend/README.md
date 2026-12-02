# RSAT Clinic frontend (Next.js)

หน้าตาใหม่ของระบบตาม D91 เรียก REST API ของ Django (`/api/v1/`, ดู `docs/api.md`) บนโดเมนเดียวกัน
Next.js ให้บริการเฉพาะ `/app/*` ส่วนเส้นทางอื่นทั้งหมด (API, เข้าระบบ, 2FA, หน้าเดิมที่ยังไม่ย้าย) ส่งต่อไป Django
จึงใช้ session cookie, CSRF และ 2FA ของ Django ได้ตรง ๆ ไม่มี token ในเบราว์เซอร์ และไม่ต้องเปิด CORS

## รันตอนพัฒนา

ต้องเปิด Django ก่อน (`docker compose up -d web`) แล้วเลือกวิธีใดวิธีหนึ่ง

```bash
# บนเครื่อง (Node 22)
cd frontend
npm install
npm run dev            # http://localhost:3000/app  (ส่งต่อไป Django ที่ 127.0.0.1:8000)

# หรือใน Docker
docker compose up -d frontend
```

เปิด http://localhost:3000/ ระบบจะพาไปหน้าเข้าระบบของ Django แล้วกลับมาที่ `/app`

## โครงสร้าง

| ที่ | ใช้ทำอะไร |
| --- | --- |
| `next.config.ts` | `basePath: /app` และส่งต่อเส้นทางอื่นไป Django (`DJANGO_URL`) |
| `src/lib/api.ts` | เรียก API พร้อม CSRF และพาไปเข้าระบบเมื่อได้ 401 |
| `src/lib/format.ts` | วันที่ พ.ศ. และเวลารอภาษาไทย |
| `src/lib/types.ts` | รูปแบบข้อมูลที่ API ตอบ |
| `src/components/` | AppShell (เมนูข้าง/ล่าง, ค้นหาทุกหน้า, เลือกสาขา), `ui.tsx` (ปุ่ม, การ์ด, แถบขั้นตอน, แท็บ, เมนู ⋯), `feedback.tsx` (toast, หน้าต่างยืนยัน) |
| `src/app/` | หน้า: กระดานคิว, ผู้รับบริการ, ลงทะเบียน, โปรไฟล์, รอบบริการ, ปิดรอบ |

หน้าที่ยังไม่ย้าย (Lab, Pre/Post-test, นัด, ส่งต่อ, รายงาน, ตั้งค่า) เมนูจะเปิดหน้า Django เดิม

## กติกา

- ทุกข้อมูลมาจาก `/api/v1/` เท่านั้น ห้ามเก็บข้อมูลผู้รับบริการใน localStorage หรือ sessionStorage
- ห้ามแสดงหรือขอ PII ผ่าน API ใหม่โดยไม่มีช่องทางเปิดดูที่บันทึก audit
- ข้อความ error ใช้ `detail` ภาษาไทยจาก API ได้เลย
- ล็อกเวอร์ชันแพ็กเกจแบบตายตัว และรัน `npm audit` ก่อนอัปเดต
- ตรวจด้วย `npm test`, `npm run typecheck` และ `npm run build` ก่อน commit
- แนวทาง UX อยู่ใน D92: ปุ่มหลักปุ่มเดียวต่อรายการ, ยืนยันด้วย `useConfirm()`, แจ้งผลด้วย `useAction()`/`useToast()`, วันที่ใช้ `thdate()`
