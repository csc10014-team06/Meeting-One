# D20 kế hoạch 3 — Giao diện (UI/UX) cho app tập trung vào cuộc họp

> Bản tiếng Việt của `docs/plans/d20-3-ui-meeting-first.md`. Nếu hai bản khác nhau, **bản tiếng Anh là bản chính**.

Quyết định: `docs/decisions.md` D20 (lên lịch họp được thay đổi bởi D21: app tự gửi e-mail, không dùng Google Calendar). Trạng thái: đang làm (một phần đã xong, xem bên dưới), cập nhật 11/12. Một người
làm (thiết kế + frontend). Phụ thuộc vào contract của kế hoạch 1 và 2.

## Mục tiêu
App phải cho thấy đây là công cụ **quản lý cuộc họp**: lên lịch họp, họp trên Google Meet, tải bản ghi lên, duyệt
transcript, biên bản và các việc, rồi chuyển việc sang Notion. Thứ tự làm:
1. **Các màn hình D20** (bên dưới) — việc chính của kế hoạch này.
2. **Một đợt chỉnh giao diện ngắn** — thầy yêu cầu cải thiện giao diện nói chung. **Ưu tiên thấp hơn: làm sau cùng**,
   chỉ khi các màn hình D20 đã chạy trọn vẹn; hết thời gian thì bỏ qua.

Thiết kế trước trên Figma, rồi code theo các frame đã được duyệt.

## Đã làm xong (không cần làm lại)
| Việc | Ở đâu | PR |
|---|---|---|
| Bỏ phần quản lý việc trong app: bảng việc, lịch hạn chót, trạng thái làm việc (Cần làm / Đang làm / Xong), ghi chú tiến độ, phần sửa trạng thái của khách, thanh tiến độ dự án, cùng CSS và chuỗi chữ của chúng | backend, frontend, contract 0.3.1 | #17 |
| "Việc của tôi" là danh sách chỉ xem (việc, cuộc họp, bằng chứng, dự án, hạn chót, cờ; gắn cờ + rút cờ) | `MyTasksPage` (`/tasks`) | #17 |
| Bố cục Trang chủ mới: thẻ "Cuộc họp chờ xác nhận" (chủ trì) và "Cuộc họp đang xử lý"; bên trái "Dự án gần đây" (cuộc họp mới nhất lên trước; mũi tên mở danh sách cuộc họp của dự án ngay tại chỗ, bấm tên thì sang trang dự án; có nhóm cuộc họp không thuộc dự án); bên phải lịch tháng các cuộc họp với mục "Sắp tới" | `HomePage`, `MeetingCalendar`, `monthGrid` | #18 |

Phần còn phải làm được **in đậm** trong danh sách màn hình.

## Điều hướng (thanh bên)
| Hiện tại | Sau D20 |
|---|---|
| Nút "Cuộc họp mới" | **Hai nút: "Lên lịch họp" và "Tải bản ghi lên"** |
| Trang chủ | Trang chủ (đã xong; kế hoạch 1 thêm lịch họp vào lịch tháng) |
| Dự án | Dự án |
| Công việc (danh sách chỉ xem) | **"Việc của tôi" có link Notion** |
| Cờ cần xử lý (chủ trì) | **"Cần xử lý" (chủ trì/chủ dự án) — các cờ cần sửa trên Notion** |
| — | **"Lịch họp" — các cuộc họp đã lên lịch, sắp tới và đã qua** |

Route: thêm `/plans`, `/plans/new`, `/plans/:id`, `/plans/:id/edit`. `/tasks` giữ đường dẫn; `/my-tasks` vẫn chuyển
hướng về `/tasks`.

## Các màn hình
### Thay đổi
1. **Trang chủ** (`HomePage`): bố cục đã xong. **Còn lại: thêm các lịch họp của kế hoạch 1** vào lịch tháng và vào
   "Sắp tới": truyền vào dưới dạng item `CalMeeting` (`date`, `title`, `to` = trang lịch họp, `sub` = giờ · dự án); trong
   "Sắp tới" hiện giờ và link Meet. Không đổi gì khác.
2. **Trang cuộc họp** (`MeetingPage`, tab việc): **mỗi việc đã duyệt có link "Mở trong Notion" khi đã chuyển.**
   **Phần đầu trang: trạng thái chuyển** — Đang chuyển / Đã chuyển N việc / K việc lỗi + Thử lại (chỉ chủ trì) / nhãn
   "Xuất thử" khi ở chế độ giả. **Nếu cuộc họp đến từ một lịch họp:** link Meet, giờ đã lên lịch và người tham dự ở phần
   đầu trang. Người phụ trách, hạn chót (+ "nói là: …"), bằng chứng: giữ nguyên.
3. **Trang duyệt** (`ReviewPage`): **nút xác nhận ghi "Xác nhận và chuyển sang Notion"; hộp thoại xác nhận nói rõ sau
   đó các việc chỉ xem được trong MeetingOne.** Việc sửa trước khi xác nhận giữ nguyên (D13).
4. **Tải lên** (`NewMeetingPage`): **ô chọn "Bản ghi của cuộc họp đã lên lịch" (không bắt buộc)** (các lịch họp của
   tôi đã bắt đầu và chưa có bản ghi); chọn thì điền sẵn tiêu đề, dự án và người tham gia.
5. **Việc của tôi** (`MyTasksPage`): danh sách chỉ xem đã xong. **Thêm cho mỗi dòng: "Mở trong Notion"; nhóm theo dự
   án/cuộc họp; lọc "Có báo vấn đề"; khi trống thì giải thích là việc nằm trên Notion.** Form gắn cờ và rút cờ: giữ
   nguyên.
6. **Cần xử lý** (`FlagsPage`): **mỗi cờ: việc, người gắn cờ, lý do, ghi chú, người đề xuất, bằng chứng; hành động
   "Mở trong Notion" (chính) và "Đã xử lý trong Notion" (mở ô trả lời rồi đánh dấu xong). Bỏ các nút
   giữ/sửa/giao lại/xóa cũ.**
7. **Trang dự án** (`ProjectPage`): thanh tiến độ đã bỏ. **Thêm: dòng thời gian cuộc họp (đã lên lịch + đã họp), số
   việc theo thành viên (tổng / trên Notion / cờ đang mở), nút "Lên lịch họp cho dự án".**
8. **Hộp thoại xóa cuộc họp**: **thêm một dòng "Các việc đã chuyển sang Notion vẫn giữ trong Notion".**

### Mới (cần kế hoạch 1)
9. **Form Lên lịch họp**: tiêu đề, dự án, ngày, giờ bắt đầu/kết thúc, người tham dự (ô chọn người; thành viên dự án
   được chọn sẵn), nội dung họp, link Meet không bắt buộc (để trống thì app tự tạo). Ghi chú dưới form: "MeetingOne sẽ
   gửi e-mail mời kèm link Meet cho người tham dự, và nhắc lại 1 tiếng trước giờ họp" (D21).
10. **Trang lịch họp**: giờ, link Meet (sao chép + mở), người tham dự, nội dung họp, trạng thái link Meet (đã tạo / dán
    tay / lỗi + Thử lại / chưa có + "Tạo link Meet"), nhãn đã hủy, người tổ chức có Sửa / Hủy (hộp thoại xác nhận nói
    rõ ai sẽ nhận e-mail), và sau giờ bắt đầu thì có "Tải bản ghi lên" (sang trang tải lên với lịch họp chọn sẵn); khi
    đã gắn bản ghi thì có "Xem biên bản". Không có link Google Calendar (D21).
11. **Danh sách Lịch họp**: hai tab Sắp tới / Đã qua; mỗi dòng dẫn tới trang lịch họp.

## Đợt chỉnh giao diện (thầy yêu cầu "cải thiện UI") — ưu tiên thấp hơn, làm sau cùng
Chỉ bắt đầu khi màn hình 1-11 đã chạy trọn vẹn; hết thời gian thì bỏ qua.
1. Liệt kê các vấn đề trên màn hình hiện tại trong một trang Figma "D20 audit"; cả nhóm chọn điểm nào cần sửa.
2. Kiểm tra ít nhất: khoảng cách/kiểu chữ khớp token v3; trạng thái đang tải / trống / lỗi trên mọi danh sách; tên và
   tiêu đề tiếng Việt dài không làm vỡ bố cục; chữ trên nút nói rõ kết quả ("Chuyển sang Notion", không phải "OK");
   mỗi màn hình chỉ có một hành động chính.
3. Các điểm nhỏ đã biết: bảng việc ở trang dự án và "Việc của tôi" trên điện thoại 375 px; lịch tháng ở Trang chủ khi
   xếp dọc trên máy tính bảng (≤ 1080 px) hơi rộng.

## Luật (theo các quyết định của nhóm)
- Mọi chuỗi chữ đều có trong cả `strings.vi.ts` và `strings.en.ts` (D14). Tiếng Việt là ngôn ngữ demo.
- `confidence` chỉ để hiển thị ("Độ tin cậy thấp" khi dưới 0.6), không bao giờ quyết định một nút bấm (luật 2).
- Hạn chót không rõ thì hiện "Chưa rõ hạn" kèm lời gốc; không bao giờ tự bịa ngày (luật 6).
- Kết quả Notion ở chế độ giả phải có nhãn trên màn hình (D07).
- Chữ từ transcript, URL Notion và dữ liệu người dùng nhập được hiển thị dạng chữ, không bao giờ là HTML thô; link ra
  ngoài mở với `rel="noopener noreferrer"` và chỉ cho `https://meet.google.com/` và
  `https://www.notion.so/` (hoặc domain Notion đã cấu hình).
- Dễ tiếp cận: dùng được bằng bàn phím, ô nhập có nhãn, focus quay lại sau hộp thoại (skill `frontend-a11y`).
- Chạy tốt ở máy tính 1280 px và điện thoại 375 px.

## Phần frontend
- API: chạy `npm run gen:api` sau khi có contract 0.4.0; hook trong `src/api/plans.ts` (mới) và `src/api/tasks.ts` /
  `work.ts` (thay đổi: các trường Notion, body mới khi xử lý cờ, trạng thái chuyển + thử lại).
- Chế độ mock: thêm handler MSW cho mọi endpoint mới/thay đổi để màn hình chạy được với `VITE_MOCK=1` trước khi có backend.
- Test (vitest): kiểm tra form lịch họp (kết thúc sau bắt đầu, ít nhất một người tham dự), các trạng thái trang lịch họp
  (link Meet đã tạo / dán tay / lỗi / chưa có, đã hủy), lịch họp hiện trên lịch tháng ở Trang chủ, link Notion ở Việc của tôi, xử lý cờ kèm trả
  lời ở trang Cần xử lý, các trạng thái chuyển Notion của cuộc họp, tải lên kèm lịch họp.
- `npm run typecheck`, `npm test`, `npm run build` phải chạy qua.

## Làm song song
Ba kế hoạch làm cùng lúc, mỗi kế hoạch một người. Luật chung (giống nhau ở cả ba kế hoạch):
1. **Contract trước, trong một PR.** Người làm kế hoạch 1 và 2 viết cả hai phần thay đổi contract (`docs/openapi.yaml`
   0.4.0, `docs/api-contract.md`) trong một PR; người làm kế hoạch 3 xem lại. Code backend và frontend bắt đầu khi PR này
   đã merge (mục tiêu: ngày 1). Phần Figma của kế hoạch 3 không cần chờ.
2. **Một nhánh tích hợp `d20`.** Mọi kế hoạch merge vào `d20`, không merge vào nhánh chính. `d20` chỉ vào nhánh chính khi
   cả ba kế hoạch đã xong và luồng "lên lịch -> tải lên -> duyệt -> xác nhận -> Notion -> gắn cờ -> xử lý" chạy được.
   Lý do: kế hoạch 2 khóa các việc đã chuyển sang Notion và đổi body xử lý cờ mà trang Cần xử lý hiện tại đang dùng,
   nên có kế hoạch 2 mà thiếu kế hoạch 3 thì app bị lỗi.
3. **Migration:** kế hoạch 1 là `0008`, kế hoạch 2 là `0009`. Ai merge sau thì đặt `down_revision` của mình trỏ tới
   revision của người kia, để chỉ có một head (`test_migrations.py` kiểm tra điều này).
4. **File dùng chung** (`backend/services/notify.py`, `backend/settings.py`, `.env.example`, `docs/test-checklist.md`):
   chỉ thêm dòng; không sắp xếp lại hay format lại, để merge cho dễ.
5. **Phần liên quan hai kế hoạch:** "lịch họp sắp tới" trên trang tổng quan dự án cần bảng của kế hoạch 1. Kế hoạch 2 tạm
   bỏ qua phần này; ai merge vào `d20` sau cùng thì thêm vào.

## Các bước (một người làm)
Kế hoạch này do một người làm: thiết kế và frontend. Bắt đầu từ `main` sau khi #17 và #18 đã merge.
1. Frame Figma cho màn hình 2-11 (máy tính + điện thoại); Trang chủ chỉ cần thêm phần lịch họp. Cả nhóm duyệt.
2. Xem lại phần thay đổi contract của kế hoạch 1 và 2 trước khi hai người đó code.
3. Điều hướng, Lịch họp, form/trang lịch họp, ô chọn khi tải lên, lịch họp trên Trang chủ, chạy với `VITE_MOCK`.
4. Tab việc của cuộc họp, xác nhận ở trang duyệt, Việc của tôi, Cần xử lý, trang dự án và hộp thoại xóa, chạy với `VITE_MOCK`.
5. Chuyển sang backend thật khi kế hoạch 1 và 2 đã merge vào `d20`; kiểm tra hai ngôn ngữ trên máy tính + điện thoại.
6. **Ưu tiên thấp hơn, làm sau cùng:** đợt chỉnh giao diện ở trên.

Kết quả: PR frontend vào `d20` kèm ảnh chụp màn hình, `npm run typecheck`, `npm test`, `npm run build` chạy qua.

## Xong khi
Màn hình 1-11 khớp frame đã duyệt trên máy tính và điện thoại, đủ hai ngôn ngữ, luồng "lên lịch -> tải lên -> duyệt ->
xác nhận -> Notion -> gắn cờ -> xử lý" chạy trọn vẹn trên localhost, và PR có kèm ảnh chụp màn hình. Đợt chỉnh giao diện
không bắt buộc.
