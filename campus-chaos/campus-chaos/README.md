# Event Labs

Chạy thử một sự kiện trên máy tính trước khi làm thật. Các ban AI cùng điều hành, một AI tên Chaos tạo sự cố. Hệ thống trả lời hai câu hỏi: kế hoạch này có chạy đúng không, và chuyện gì có thể xảy ra mà mình chưa nghĩ tới.

## Mở lên dùng

Cần Python 3.12 và Node 22 trở lên. Lần đầu:

```sh
make setup          # cài đặt
cp .env.example .env
make login          # đăng nhập Mistral trên trình duyệt, key tự lưu vào .env
make start          # rồi mở http://127.0.0.1:8000
```

Những lần sau chỉ cần `make start`. Không có AI vẫn dùng được phần tạo kế hoạch, "Kiểm tra nhanh" và "Phân tích rủi ro".

## Dùng thế nào

Lần đầu mở trang, nhập tên của bạn. Không có mật khẩu; tên chỉ để lưu kịch bản và lịch sử.

1. **Tạo sự kiện** theo từng bước: chọn loại sự kiện, hệ thống điền sẵn, bạn chỉnh rồi bấm Tiếp tục. Hoặc mở một kế hoạch có sẵn.
2. **Kiểm tra nhanh**: máy chạy thử sự kiện 200 lần, mỗi lần đổi ngẫu nhiên người vắng, thiết bị hỏng, khách đến muộn. Không dùng AI.
   **Phân tích rủi ro**: máy bỏ thử từng người, từng thiết bị, tăng dần lượng khách và thử từng cách sửa, mất khoảng một phút. Kết quả cho biết rủi ro ảnh hưởng lớn nhất, thứ mà một mình nó hỏng cũng đủ làm kế hoạch không đạt, cách sửa nào đáng làm và cách nào chưa cần. Bấm "Áp dụng" để sửa luôn vào kế hoạch. Không dùng AI.
3. **Bắt đầu mô phỏng**: hệ thống báo trước thời gian dự kiến rồi mới chạy. Sau đó mỗi ban là một AI, tự trao đổi và ra quyết định. Thêm một AI tên Chaos đọc kế hoạch, tìm điểm yếu rồi gây sự cố. Bạn thấy tin nhắn chạy giữa các ban, mỗi tin tóm tắt một câu. Một lần chạy mất khoảng 10 đến 25 phút, đóng trang vẫn chạy tiếp.
4. **Đọc báo cáo**: tám phần, từ kết luận, phát hiện chính, đề xuất cải thiện, tới từng sự cố và trao đổi giữa các ban. Tải được file Word hoặc lưu PDF.
5. **Sửa kế hoạch, chạy lại** với đúng các sự cố cũ, rồi so sánh hai lần.

## Đưa lên mạng cho người khác dùng

Trong `.env`, đặt `CAMPUS_ALLOWED_HOSTS` là tên miền sẽ dùng và nên đặt `CAMPUS_DAILY_RUNS` (ví dụ 20), vì mỗi lần mô phỏng dùng lượt AI của tài khoản bạn. Sau đó chọn một cách:

- **Máy của bạn + đường hầm**: `make start`, rồi mở cửa sổ khác chạy `cloudflared tunnel --url http://localhost:8000`. Máy phải bật trong suốt buổi demo. Với cách này đặt `CAMPUS_ALLOWED_HOSTS=*.trycloudflare.com`.
- **Máy chủ riêng**: `make docker`. Cần một ổ lưu trữ cố định gắn vào `/app/data`, nếu không thì mất dữ liệu mỗi lần khởi động lại. Chỉ chạy một bản, không nhân nhiều bản.

Không dùng được dịch vụ kiểu Vercel, vì mỗi lần mô phỏng chạy liên tục 10 đến 25 phút.

Toàn bộ dữ liệu nằm trong `data/eventlab.db`. Muốn sao lưu thì tắt máy chủ rồi chép cả thư mục `data/`.

## Các ban

Bốn ban luôn có: Director, Finance, HR, Logistics. Bạn thêm ban khác tùy sự kiện (Program, Marketing, Technical, Security hoặc tự đặt), tối đa 12. Mỗi quyền, như điều người hay đổi lịch, chỉ một ban giữ.

## Hệ thống hoạt động ra sao

- **AI chỉ đề xuất.** Mọi đề xuất phải qua một bước kiểm tra bằng luật: người đó có rảnh không, phòng có đủ chỗ không, còn tiền không. Đạt thì thế giới mô phỏng mới thay đổi.
- **Con số do code tính**, AI chỉ viết nhận xét và phải dẫn chứng.
- **Khách là chương trình theo quy tắc**, không phải AI.
- Báo cáo đặt ba kết quả cạnh nhau: không có sự cố, có sự cố mà không ai xử lý, có sự cố và các ban xử lý.

## Giới hạn

- Kết quả phụ thuộc vào giả định bạn nhập. Đây là công cụ tìm điểm yếu, không phải dự báo.
- Mẫu GDG DevFest chỉ dùng lịch, số người theo nhóm và ngân sách tổng hợp. Số đăng ký, tỷ lệ đến, thời gian phục vụ và xác suất rủi ro là giả định.
- Tắt máy chủ giữa chừng thì lần chạy đó dừng hẳn, chỉ xem lại được, không chạy tiếp được.
- AI có thể quyết định khác nhau ở mỗi lần, nên một lần chạy chưa đủ để kết luận.
- Không có đăng nhập: ai có đường dẫn cũng dùng được và ai nhập cùng tên sẽ thấy chung kịch bản. Chỉ phù hợp cho demo.

## Cho người phát triển

| Thư mục | Nội dung |
|---|---|
| `templates/` | ba kế hoạch mẫu; kế hoạch bạn lưu nằm trong cơ sở dữ liệu |
| `backend/campus/simulation/` | thế giới mô phỏng, phần chạy nhanh và phần phân tích rủi ro |
| `backend/campus/runtime/` | các AI, chỉ dẫn, công cụ, điều phối một lần chạy |
| `backend/campus/validation/` | bước kiểm tra đề xuất |
| `backend/campus/reporting/` | số liệu, báo cáo và file Word |
| `frontend/` | trang web |
| `experiments/` | bộ thí nghiệm C0–C7 và thí nghiệm điểm yếu cài sẵn |
| `backend/campus/storage/` | cơ sở dữ liệu SQLite và nhật ký |
| `data/eventlab.db` | dữ liệu: người dùng, kịch bản, lần chạy, nhật ký, báo cáo |
| `runs/` | bản gốc dạng file của các lần chạy trước khi có cơ sở dữ liệu, đã nhập vào `data/` |
| `doc/` | tài liệu mô tả hệ thống để viết báo cáo |

```sh
make test                                             # test backend và frontend, dùng model giả
.venv/bin/python tools/inspect_run.py <run_id>        # tóm tắt một lần chạy
.venv/bin/python experiments/run_suite.py --check     # kiểm tra cấu hình thí nghiệm, không gọi AI
.venv/bin/python experiments/run_suite.py --seeds 42  # chạy thí nghiệm thật, cần máy chủ đang mở
.venv/bin/python experiments/analyze_suite.py         # tổng hợp kết quả, không gọi AI
```

Test web cần máy chủ model giả ở cổng 8001:

```sh
CAMPUS_FAKE_MODEL=1 CAMPUS_MAX_ACTIVE=4 .venv/bin/python -m uvicorn --app-dir backend --factory campus.api.app:server --port 8001
cd frontend && npx playwright test                                 # model giả
cd frontend && npx playwright test -c playwright.live.config.ts    # AI thật ở cổng 8000, tốn token
```

Model giả chỉ để thử chương trình, không phải bằng chứng các ban AI làm việc tốt. Nguồn bên ngoài: `THIRD_PARTY_NOTICES.md`.
