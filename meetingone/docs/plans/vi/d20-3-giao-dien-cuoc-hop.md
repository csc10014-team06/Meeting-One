# D20 kế hoạch 3 — Giao diện (UI/UX) cho app tập trung vào cuộc họp

> Bản tiếng Việt của `docs/plans/d20-3-ui-meeting-first.md`. Nếu hai bản khác nhau, **bản tiếng Anh là bản chính**.

Quyết định: `docs/decisions.md` D20. Trạng thái: kế hoạch, chưa làm. Một người làm (thiết kế + frontend). Phụ thuộc vào contract của kế hoạch 1 và 2.

## Mục tiêu
App phải cho thấy đây là công cụ **quản lý cuộc họp**: lên lịch họp, họp trên Google Meet, tải bản ghi lên, duyệt
transcript, biên bản và các việc, rồi chuyển việc sang Notion. Thầy cũng yêu cầu cải thiện giao diện nói chung, nên kế
hoạch này gồm các màn hình D20 thay đổi và, với **ưu tiên thấp hơn**, một đợt chỉnh sửa ngắn (làm sau cùng, chỉ khi các
màn hình D20 đã chạy trọn vẹn). Thiết kế trước trên Figma, rồi code theo các
frame đã được duyệt.

## Điều hướng (thanh bên)
| Hiện tại (v3) | Sau D20 |
|---|---|
| Nút Cuộc họp mới | Hai nút: "Lên lịch họp" và "Tải bản ghi lên" |
| Trang chủ | Trang chủ (tập trung vào cuộc họp, xem bên dưới) |
| Dự án | Dự án |
| Việc (bảng việc) | "Việc của tôi" — danh sách chỉ xem, có link Notion và cờ |
| Cờ (chủ trì) | "Cần xử lý" (chủ trì/chủ dự án) — các cờ cần sửa trên Notion |
| — | "Lịch họp" — các cuộc họp đã lên lịch, sắp tới và đã qua |
Route: thêm `/plans`, `/plans/new`, `/plans/:id`, `/plans/:id/edit`; `/tasks` giữ đường dẫn nhưng thành danh sách chỉ
xem (đã là `MyTasksPage` từ đợt dọn dẹp v0.3.1); `/my-tasks` vẫn chuyển hướng về `/tasks`.

## Các màn hình
### Thay đổi
1. **Trang chủ** (`HomePage`): **bố cục đã làm xong** (Long yêu cầu, 11/12): thẻ cuộc họp chờ xác nhận và đang xử lý;
   "Dự án gần đây" (dự án theo cuộc họp mới nhất; mũi tên mở danh sách cuộc họp của dự án, bấm tên thì sang trang dự
   án; có nhóm cuộc họp không thuộc dự án); lịch tháng các cuộc họp (`MeetingCalendar`, bắt đầu từ thứ Hai) với mục
   "Sắp tới" bên dưới. Kế hoạch này thêm các lịch họp của kế hoạch 1 vào lịch (item `CalMeeting` có giờ và link Meet)
   và vào "Sắp tới".
2. **Trang cuộc họp** (`MeetingPage`, tab việc): mỗi việc đã duyệt hiện người phụ trách, hạn chót (+ "nói là: …"
   lời gốc về hạn), bằng chứng (như cũ), và link "Mở trong Notion" khi đã chuyển. Phần đầu trang hiện trạng thái chuyển:
   Đang chuyển / Đã chuyển N việc / K việc lỗi + Thử lại (chỉ chủ trì) / nhãn "Xuất thử" khi ở chế độ giả.
   Nếu cuộc họp đến từ một lịch họp: hiện link Meet, giờ đã lên lịch và người tham dự ở phần đầu trang.
3. **Trang duyệt** (`ReviewPage`): nút xác nhận ghi "Xác nhận và chuyển sang Notion"; hộp thoại xác nhận nói rõ sau đó
   các việc chỉ xem được trong MeetingOne. Việc sửa trước khi xác nhận giữ nguyên (D13).
4. **Tải lên** (`NewMeetingPage`): ô chọn "Bản ghi của cuộc họp đã lên lịch" (không bắt buộc; các lịch họp của tôi đã
   bắt đầu và chưa có bản ghi); chọn thì điền sẵn tiêu đề, dự án và người tham gia.
5. **Việc của tôi** (`MyTasksPage`, đã là danh sách chỉ xem từ đợt dọn dẹp v0.3.1; kế hoạch này thêm Notion và thiết
   kế mới): danh sách nhóm theo dự án/cuộc họp; mỗi dòng:
   tên việc, hạn chót, cuộc họp, "Mở trong Notion", trạng thái cờ; "Báo vấn đề" mở form gắn cờ có sẵn (lý do, ghi chú,
   người đề xuất); "Rút lại" để rút cờ. Lọc: dự án, "Có báo vấn đề". Khi trống thì giải thích là việc nằm trên Notion.
6. **Cần xử lý** (`FlagsPage`): mỗi cờ: việc, người gắn cờ, lý do, ghi chú, người đề xuất, bằng chứng; hành động:
   "Mở trong Notion" (chính) và "Đã xử lý trong Notion" (mở ô trả lời rồi đánh dấu xong). Bỏ các nút
   giữ/sửa/giao lại/xóa cũ.
7. **Trang dự án** (`ProjectPage`): dòng thời gian cuộc họp (đã lên lịch + đã họp), các biên bản mới nhất, số việc theo
   thành viên (tổng / trên Notion / cờ đang mở), nút "Lên lịch họp cho dự án". (Thanh tiến độ đã bỏ rồi.)
8. **Hộp thoại xóa cuộc họp**: thêm một dòng "Các việc đã chuyển sang Notion vẫn giữ trong Notion".

### Mới (kế hoạch 1)
9. Form **Lên lịch họp**: tiêu đề, dự án, ngày, giờ bắt đầu/kết thúc, người tham dự (ô chọn người; thành viên dự án
   được chọn sẵn), nội dung. Ghi chú dưới form: "Google Calendar sẽ gửi lời mời qua e-mail cho người tham dự".
10. **Trang lịch họp**: thời gian, link Meet (sao chép + mở), link Google Calendar, người tham dự, nội dung, trạng thái
    lịch (đã tạo / nhãn thử / lỗi + Thử lại), người tổ chức có nút Sửa / Hủy (có hộp thoại xác nhận), và sau giờ bắt đầu
    có nút "Tải bản ghi lên" (mở trang tải lên với lịch họp chọn sẵn); khi đã gắn bản ghi thì có "Xem biên bản".
11. Danh sách **Lịch họp**: tab Sắp tới / Đã qua; mỗi dòng mở trang lịch họp.

## Đợt chỉnh giao diện (thầy yêu cầu "cải thiện UI") — ưu tiên thấp hơn, làm sau cùng
Chỉ bắt đầu khi màn hình 1-11 đã chạy trọn vẹn; hết thời gian thì bỏ qua.
Liệt kê các vấn đề trên màn hình hiện tại trước (một trang Figma "D20 audit"), rồi sửa những điểm cả nhóm đồng ý.
Kiểm tra ít nhất: khoảng cách/kiểu chữ thống nhất với token v3, trạng thái đang tải/trống/lỗi trên mọi danh sách,
tên và tiêu đề tiếng Việt dài không làm vỡ bố cục, chữ trên nút nói rõ kết quả ("Chuyển sang Notion", không phải "OK"),
và mỗi màn hình chỉ có một hành động chính.

## Luật (theo các quyết định của nhóm)
- Mọi chữ đều có trong cả `strings.vi.ts` và `strings.en.ts` (D14). Tiếng Việt là ngôn ngữ demo.
- `confidence` chỉ để hiển thị ("Độ tin cậy thấp" khi dưới 0.6), không bao giờ quyết định một nút bấm (luật 2).
- Hạn chót không rõ thì hiện "Chưa rõ hạn" kèm lời gốc; không bao giờ tự đặt ngày (luật 6).
- Kết quả lịch/Notion giả phải được ghi rõ trên màn hình (D07).
- Chữ từ transcript, URL Notion và dữ liệu người dùng nhập được hiển thị dạng chữ, không bao giờ là HTML thô; link ngoài
  mở với `rel="noopener noreferrer"` và chỉ cho `https://meet.google.com/`, `https://calendar.google.com/` và
  `https://www.notion.so/` (hoặc domain Notion đã cấu hình).
- Dễ tiếp cận: dùng được bằng bàn phím, ô nhập có nhãn, focus quay lại chỗ cũ sau khi đóng hộp thoại (skill `frontend-a11y`).
- Chạy tốt ở màn hình máy tính 1280 px và điện thoại 375 px.

## Việc của frontend
- API: chạy `npm run gen:api` sau khi có contract 0.4.0; hook trong `src/api/plans.ts` (mới) và `src/api/tasks.ts` /
  `work.ts` (thay đổi: bỏ trạng thái làm việc, body mới khi xử lý cờ, trạng thái chuyển + thử lại).
- Chế độ mock: thêm handler MSW cho mọi endpoint mới/thay đổi để màn hình chạy được với `VITE_MOCK=1` trước khi có backend.
- Đã bỏ trong đợt dọn dẹp v0.3.1: bảng việc, lịch hạn chót, nút trạng thái làm việc, ghi chú tiến độ, phần sửa trạng
  thái của khách và thanh tiến độ dự án (cùng CSS của chúng).
- Test (vitest): kiểm tra form lịch họp (kết thúc sau bắt đầu, ít nhất một người tham dự), các trạng thái trang lịch họp
  (đã tạo / lỗi / thử / đã hủy), gắn cờ + rút cờ ở Việc của tôi, xử lý cờ kèm trả lời ở trang Cần xử lý, các trạng thái
  chuyển Notion của cuộc họp, tải lên kèm lịch họp.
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
Kế hoạch này do một người làm: thiết kế và frontend.
1. Trang Figma "D20 audit" và frame cho màn hình 1-11 (máy tính + điện thoại); cả nhóm duyệt.
2. Xem lại phần thay đổi contract của kế hoạch 1 và 2 trước khi hai người đó code.
3. Điều hướng, Trang chủ, Lịch họp, form/trang lịch họp và ô chọn khi tải lên, chạy với `VITE_MOCK`.
4. Tab việc của cuộc họp, xác nhận ở trang duyệt, Việc của tôi, Cần xử lý, trang dự án và hộp thoại xóa, chạy với `VITE_MOCK`.
5. Chuyển sang backend thật khi kế hoạch 1 và 2 đã merge vào `d20`; kiểm tra hai ngôn ngữ trên máy tính + điện thoại.
6. Ưu tiên thấp hơn, làm sau cùng: đợt chỉnh giao diện ở trên.
Kết quả: PR frontend vào `d20` kèm ảnh chụp màn hình, `npm run typecheck`, `npm test`, `npm run build` chạy qua.

## Xong khi
Cả 11 màn hình khớp frame đã duyệt trên máy tính và điện thoại, đủ hai ngôn ngữ (không bắt buộc đợt chỉnh giao diện), luồng "lên lịch -> tải lên -> duyệt
-> xác nhận -> Notion -> gắn cờ -> xử lý" chạy trọn vẹn trên localhost, và PR có kèm ảnh chụp màn hình.
