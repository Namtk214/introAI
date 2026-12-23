# Event Labs: kiến trúc hệ thống

Tài liệu này mô tả hệ thống được xây như thế nào và vì sao. Phần cách dùng, kết quả chạy thật và ảnh màn hình nằm ở `2-logic-va-use-case.md`.

## 1. Event Labs là gì

Event Labs giúp người tổ chức sự kiện chạy thử kế hoạch trên máy tính trước ngày diễn ra. Người dùng nhập kế hoạch. Nhiều AI đóng vai các ban tổ chức cùng điều hành, một AI khác tên Chaos cố tình gây sự cố. Cuối cùng hệ thống trả lời hai câu hỏi:

1. Với kế hoạch và nhân sự này, sự kiện có diễn ra đúng dự kiến không?
2. Chuyện gì có thể xảy ra mà ban tổ chức chưa nghĩ tới?

Hệ thống dùng được cho nhiều loại sự kiện. GDG DevFest chỉ là một trong ba kịch bản mẫu.

## 2. Sơ đồ tổng thể

![Sơ đồ kiến trúc](images/so-do-kien-truc.png)

| Phần | Việc nó làm | Công nghệ |
|---|---|---|
| Giao diện | nhập kế hoạch, theo dõi, đọc báo cáo | React 19, TypeScript, Vite, GSAP |
| Máy chủ API | nhận yêu cầu, quản lý các lần chạy, gửi diễn biến về trình duyệt | Python 3.12, FastAPI |
| Điều phối AI | giữ phiên riêng cho từng ban, quyết định lúc nào ban nào được gọi | OpenHarness (thư viện mã nguồn mở) |
| Mô hình AI | hiểu tình huống, trao đổi, đề xuất | Mistral, `mistral-large-4-0` |
| Bước kiểm tra | chặn đề xuất không khả thi | Python, luật cứng |
| Thế giới mô phỏng | khách, hàng chờ, lịch, thiết bị, tiền | Python, mô phỏng theo sự kiện rời rạc |
| Phân tích rủi ro | chạy lại mô phỏng nhiều lần để đo rủi ro | Python, phương pháp Monte Carlo |
| Lưu trữ | người dùng, kịch bản, nhật ký, báo cáo | SQLite |

## 3. Quyết định thiết kế quan trọng nhất

**AI chỉ được đề xuất. Code mới được thay đổi thế giới và tính số liệu.**

Mô hình ngôn ngữ giỏi trao đổi và nghĩ ra phương án, nhưng có thể bịa số hoặc điều một người đang bận. Vì vậy:

- AI không ghi trực tiếp vào thế giới mô phỏng. AI chỉ gọi được những công cụ có sẵn, ví dụ "mở thêm quầy" hay "đổi giờ".
- Mỗi đề xuất đi qua bước kiểm tra bằng luật. Không đạt thì bị trả lại kèm lý do cụ thể để AI tìm cách khác.
- Số khách, thời gian chờ, số phiên trễ và ngân sách đều do code tính.
- Nhận định AI viết trong báo cáo phải kèm mã bằng chứng. Mã không có thật thì bị từ chối.

Trong lần chạy GDG DevFest bằng AI thật, 32 đề xuất được đưa ra, 14 đề xuất bị bước kiểm tra chặn và 2 đề xuất bị ban khác từ chối. Nếu không có bước này, một nửa số đề xuất vẫn được thực hiện dù không khả thi hoặc không được đồng ý.

### AI làm gì, code làm gì

| Do AI thật tạo ra | Do code tính hoặc tạo ra |
|---|---|
| tin nhắn giữa các ban | khách đến, xếp hàng, vào phiên, bỏ về |
| đề xuất và lý do | kiểm tra đề xuất |
| quyết định duyệt hay từ chối | trễ giờ, hàng chờ, ngân sách |
| sự cố Chaos chọn, thời điểm và lý do | hậu quả của sự cố |
| kết luận và nhận xét trong báo cáo | "Phát hiện chính", bảng so sánh, thử các cách sửa |

Hình mạng AI trên trang chủ là hình minh họa, có ghi chữ "Minh họa".

## 4. Các ban AI

Bốn ban bắt buộc: **Director** (phân công, duyệt), **Finance** (tiền), **HR** (nhân sự), **Logistics** (quầy, phòng, đồ dùng). Người dùng thêm ban khác, tổng cộng tối đa 12, ví dụ Program, Marketing, Technical, Experience, Analytics hoặc ban tự đặt tên.

- Mỗi ban là một phiên AI riêng, có nhiệm vụ, phong cách, trí nhớ và bộ công cụ riêng.
- Mỗi quyền chỉ một ban giữ. Ban nào không có trong kế hoạch thì quyền đó về Director. Vì thế các ban buộc phải hỏi nhau: muốn thêm người ở cổng, Logistics phải hỏi HR.
- Mọi ban chỉ biết phần việc của mình và những gì đã xảy ra. Các ban không thấy kế hoạch của Chaos.

| Quyền | Hành động làm được |
|---|---|
| Nhân sự | điều người sang vị trí khác |
| Vận hành | mở thêm quầy, đổi địa điểm, đặt thêm đồ |
| Chương trình | đổi giờ, hủy hoạt động, tìm người thay thế |
| Kỹ thuật | khắc phục thiết bị |
| Truyền thông | chạy quảng bá, gửi nhắc lịch |
| Tài chính | cắt giảm hạng mục, duyệt chi |

**Chaos** là AI đối kháng. Chaos đọc kế hoạch, tìm điểm yếu rồi chọn sự cố từ danh sách loại được phép (vắng người, hỏng thiết bị, đóng địa điểm, khách dồn đến, thiếu đồ, bị cắt tiền...). Sự cố phải dựa trên bằng chứng có trong kế hoạch, cách nhau đủ xa và không vượt số lượng người dùng cho phép. Rủi ro mà hệ thống không mô phỏng được thì Chaos ghi thành ghi chú trong báo cáo.

## 5. Một lần chạy đi qua những bước nào

![Một lần chạy](images/so-do-mot-lan-chay.png)

Thời gian trong mô phỏng tách khỏi thời gian thật. Trong lúc các ban bàn bạc, đồng hồ mô phỏng dừng lại. Hành động được duyệt cần thời gian triển khai rồi mới có hiệu lực.

Các giới hạn mặc định giúp lần chạy không kéo dài vô tận: tối đa 160 lần gọi AI, 14 lượt cho một cuộc trao đổi, 3 AI làm việc cùng lúc.

## 6. Thế giới mô phỏng

- **Khách** là chương trình chạy theo quy tắc, không phải AI. Mỗi khách có giờ đến, sở thích và mức kiên nhẫn. Chờ quá lâu thì bỏ về.
- **Hoạt động** có bốn loại: xếp hàng phục vụ (check-in), phiên trong phòng, phát đồ có số lượng (tea-break), khu tự do ra vào.
- **Hậu quả lan truyền tự nhiên**: thiếu kỹ thuật viên thì phiên không bắt đầu được, phiên trễ thì đè lên hoạt động sau.
- **Lặp lại được**: phần ngẫu nhiên dùng một mã số cố định (seed). Cùng kế hoạch, cùng mã và cùng hành động thì ra cùng kết quả. Quyết định của AI thì có thể khác nhau giữa các lần.

Kế hoạch được coi là đạt khi thỏa cả năm tiêu chí. Các ngưỡng dưới đây là mặc định và sửa được.

| Tiêu chí | Ngưỡng mặc định |
|---|---|
| Đúng giờ | không phiên nào bị hủy hoặc trễ quá 10 phút |
| Chờ vào cổng | 95% khách chờ không quá 15 phút |
| Đủ khách | ít nhất 90% mục tiêu |
| Đủ chỗ | không quá 5% lượt muốn vào phiên mà không vào được |
| Trong ngân sách | không chi vượt số tiền có |

Ngoài ra có một con số chung là **"phút khách bị mất"**: tổng thời gian khách phải chờ, bị trễ hoặc lỡ nội dung. Con số này giúp so sánh các phương án với nhau.

## 7. Phân tích rủi ro, không dùng AI

- **Kiểm tra nhanh**: chạy 200 lần, mỗi lần bốc thăm khác nhau xem ai vắng, máy nào hỏng, người dẫn nào đến muộn. Kết quả là tỷ lệ đạt từng tiêu chí.
- **Phân tích rủi ro**: bỏ thử từng người, từng thiết bị, từng người dẫn; tăng khách lên 1,25, 1,5 và 2 lần; thử từng cách sửa. Mỗi phương án chạy 120 lần với cùng bộ mã ngẫu nhiên để so sánh công bằng.

Trong các lần chạy này, sự cố được xử lý bằng vài quy tắc đơn giản (có người rảnh thì điều sang, có đồ dự phòng thì thay), không gọi AI.

Báo cáo đặt ba kết quả cạnh nhau: không có sự cố, có sự cố mà không ai xử lý, và có sự cố với các ban AI xử lý. Hiệu số giữa hai cột sau cho thấy các ban giúp được bao nhiêu.

## 8. Cơ sở dữ liệu

Toàn bộ dữ liệu nằm trong một file SQLite: `data/eventlab.db`.

| Bảng | Nội dung | Cột đáng chú ý |
|---|---|---|
| `users` | tên người dùng | `name`, `last_seen` |
| `templates` | kịch bản người dùng đã lưu | `user_id`, `body` |
| `runs` | mỗi lần chạy một dòng | `user_id`, `brief` (kế hoạch), `status`, `wall_s` (thời gian chạy), `parent_id` (chạy lại từ lần nào) |
| `events` | nhật ký từng bước, chỉ ghi thêm | `run_id`, `seq`, `event_type`, `sim_s`, `body` |
| `turns` | hội thoại gốc của từng AI | `run_id`, `role`, `messages` |
| `reports` | số liệu và phân tích của báo cáo | `metrics` |

Có thêm khung nhìn `messages` để tra cứu tin nhắn giữa các ban bằng SQL.

**Vì sao chọn SQLite:** bản demo chỉ có một máy chủ và ít người dùng, không cần cài thêm phần mềm, sao lưu bằng cách chép file. Nếu nhiều máy chủ cùng ghi thì nên chuyển sang PostgreSQL.

**Vì sao ghi nhật ký từng bước:** bảng `events` là nguồn dữ liệu chuẩn. Màn hình trực tiếp, chế độ xem lại và báo cáo đều dựng từ đó, nên luôn khớp nhau. Kế hoạch của Chaos cũng nằm trong nhật ký nhưng được che khi lần chạy chưa xong.

**Nếu máy chủ tắt giữa chừng**, lần chạy đang dở được đánh dấu là bị ngắt. Dữ liệu tới lúc đó vẫn xem lại được, nhưng không chạy tiếp được.

## 9. Giao tiếp giữa trình duyệt và máy chủ

| Đường dẫn | Việc |
|---|---|
| `POST /api/users` | ghi nhận tên người dùng |
| `GET/PUT/DELETE /api/templates` | xem, lưu, xóa kịch bản |
| `POST /api/plan-checks`, `/api/plan-insights`, `/api/plan-fixes` | kiểm tra nhanh, phân tích rủi ro, áp dụng cách sửa |
| `GET /api/estimate` | thời gian dự kiến và số chỗ trống |
| `POST /api/runs` | bắt đầu mô phỏng |
| `GET /api/runs/{id}/stream` | diễn biến trực tiếp |
| `POST /api/runs/{id}/pause`, `resume`, `step`, `stop`, `incidents` | điều khiển, thêm sự cố |
| `POST /api/runs/{id}/fork` | sửa kế hoạch rồi chạy lại với cùng sự cố |
| `GET /api/runs/{id}/report`, `report.docx` | báo cáo |
| `GET /api/compare` | so sánh hai lần chạy |

Diễn biến được máy chủ đẩy về liên tục bằng Server-Sent Events. Nếu dịch vụ mạng chặn cách này, trình duyệt tự hỏi lại máy chủ vài giây một lần.

## 10. Người dùng, bảo mật và triển khai

- Không có đăng nhập. Tên chỉ để phân biệt lịch sử và kịch bản. Tên **không phải** là lớp bảo vệ: ai nhập cùng tên sẽ dùng chung kịch bản.
- Lần chạy của ai chỉ người mang tên đó điều khiển được, người khác chỉ xem.
- Khóa AI nằm trong file `.env` trên máy chủ, không gửi về trình duyệt và không đóng gói vào Docker.
- Chỉ những tên miền được khai báo mới truy cập được.
- Mặc định tối đa 2 mô phỏng cùng lúc. Có thể đặt giới hạn số lần mỗi ngày để không dùng hết lượt AI.
- Kịch bản GDG chỉ dùng lịch, số người theo nhóm và ngân sách tổng hợp. Tên thật, số điện thoại, email không có trong dự án và không gửi cho AI.
- Có sẵn `Dockerfile`. Cách đưa lên mạng xem trong `README.md`.

## 11. Cấu trúc thư mục

| Thư mục | Nội dung |
|---|---|
| `backend/campus/domain/` | cấu trúc của một kế hoạch và các kiểm tra khi nhập |
| `backend/campus/simulation/` | thế giới mô phỏng, chạy nhanh, phân tích rủi ro |
| `backend/campus/runtime/` | phiên AI, lời chỉ dẫn, công cụ, điều phối một lần chạy |
| `backend/campus/validation/` | bước kiểm tra đề xuất |
| `backend/campus/reporting/` | số liệu, báo cáo, file Word |
| `backend/campus/storage/` | cơ sở dữ liệu và nhật ký |
| `backend/campus/api/` | API |
| `frontend/` | giao diện |
| `templates/` | ba kịch bản mẫu |
| `experiments/` | bộ thí nghiệm |

## 12. Nguồn tham khảo

- **OpenHarness** (HKUDS, giấy phép MIT): dùng trực tiếp làm vòng lặp "AI nghĩ, gọi công cụ, đọc kết quả, nghĩ tiếp".
- **marshal-factory-v2** (MIT): tham khảo ý tưởng tách vai trò với công cụ, bước kiểm tra trước khi thực hiện và nhật ký một nguồn duy nhất.
- **pi-mistral-subscription** (MIT): dùng phần đăng nhập Mistral.

Danh sách đầy đủ ở `THIRD_PARTY_NOTICES.md`.
