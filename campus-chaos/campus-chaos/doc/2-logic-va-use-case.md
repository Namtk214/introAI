# Event Labs: logic, use case và nhận xét từng màn hình

Tài liệu dùng để viết báo cáo. Kiến trúc kỹ thuật nằm ở `1-kien-truc-he-thong.md`.

Các ảnh từ mục 3 chụp trên hệ thống thật, dữ liệu chủ yếu lấy từ lần chạy bằng AI thật cho kịch bản GDG DevFest Hanoi 2026. Ảnh "So sánh" dùng hai lần chạy thật của Campus Event. Riêng ảnh "Đang chạy" dùng AI giả và có ghi chú. "Minh Anh" là tên ví dụ.

## 1. Bài toán

Ban tổ chức thường chỉ có một bảng kế hoạch. Trên giấy mọi thứ khớp nhau, nhưng ngày diễn ra có thể thiếu người, hỏng máy, khách dồn đến một lúc. Người lập kế hoạch khó thấy hết những chuyện này, nhất là hậu quả dây chuyền: một phiên trễ 20 phút có thể làm hỏng tea-break sau đó.

Event Labs cho chạy thử kế hoạch, gây sự cố có chủ đích và đo hậu quả.

## 2. Logic của hệ thống

1. **Nhập kế hoạch.** Hệ thống bắt lỗi ngay (trùng ca, thiếu người, quá sức chứa) và cảnh báo điểm đáng lo.
2. **Phân tích bằng máy tính**, không dùng AI: chạy lại sự kiện hàng nghìn lần để biết tỷ lệ đạt, rủi ro lớn nhất và cách sửa đáng làm.
3. **Mô phỏng bằng AI:** các ban lập kế hoạch, Chaos bí mật đặt sự cố, khách đến, sự cố xảy ra, các ban trao đổi rồi xử lý.
4. **Mỗi đề xuất của AI** qua kiểm tra bằng luật, rồi được duyệt: khoản chi qua Finance, việc quan trọng qua Director. Người dùng có thể bật chế độ tự mình duyệt.
5. **Báo cáo:** so ba tình huống (không sự cố, có sự cố không ai xử lý, có các ban xử lý) và đưa ra đề xuất cải thiện.
6. **Sửa và chạy lại** với đúng các sự cố cũ để so sánh.

## 3. Các use case và màn hình

### UC1. Vào hệ thống

**Người dùng:** bất kỳ ai có đường dẫn. **Các bước:** mở trang, nhập tên, vào trang chủ. Trình duyệt nhớ tên cho lần sau, bấm vào tên ở góc phải để đổi.

![Nhập tên](images/01-nhap-ten.jpg)

**Nhận xét:** chỉ có một ô nên vào rất nhanh, hợp với bản demo. Màn hình nói rõ là không có mật khẩu và người khác thấy được tên. Điểm yếu: tên không bảo vệ dữ liệu, muốn dùng thật thì cần đăng nhập.

![Trang chủ](images/02-trang-chu.jpg)

**Nhận xét:** câu tiêu đề cho biết ngay hệ thống làm gì, chỉ có một nút chính. Hình bên phải minh họa cách các ban nhắn tin cho nhau, không phải dữ liệu thật.

![Kịch bản và lịch sử](images/03-kich-ban-va-lich-su.jpg)

**Nhận xét:** ba kịch bản mẫu giúp dùng thử ngay mà không cần nhập gì. Lịch sử cho thấy kết quả từng lần bằng một câu và một nhãn "Đúng kế hoạch" hoặc "Lệch kế hoạch", lọc được theo "Của tôi".

### UC2. Tạo kế hoạch sự kiện

**Các bước:** chọn loại sự kiện, hệ thống điền sẵn, người dùng chỉnh từng phần rồi bấm Tiếp tục. Tổng cộng 9 bước, mỗi bước một câu hỏi.

![Chọn loại sự kiện](images/04-chon-loai-su-kien.jpg)

**Nhận xét:** bắt đầu bằng cách chọn loại gần giống nhất nên không phải điền từ trang trắng.

![Số khách](images/05-khach.jpg)

**Nhận xét:** chỉ cần nhập số khách mục tiêu, hệ thống tính ra số đăng ký cần có. Tỷ lệ đến 75% là giả định và sửa được.

![Chương trình](images/06-chuong-trinh.jpg)

**Nhận xét:** biểu đồ thời gian giúp nhìn ra ngay các phiên sát nhau. Ở đây các phiên trong hội trường nối tiếp nhau gần như không có khoảng nghỉ, nên một phiên trễ dễ đẩy các phiên sau trễ theo.

![Nhân sự](images/07-nhan-su.jpg)

**Nhận xét:** nhập số người theo nhóm và kỹ năng, không cần tên thật nên không lộ thông tin cá nhân. Nút "Tự xếp ca" phân người tránh trùng giờ.

![Các ban AI](images/08-cac-ban-ai.jpg)

**Nhận xét:** bốn ban bắt buộc, các ban còn lại tùy chọn. Cách này giữ được bộ khung điều hành mà vẫn tùy chỉnh theo sự kiện.

![Ngân sách](images/09-ngan-sach.jpg)

**Nhận xét:** thấy ngay số tiền dự phòng còn lại. Đây là khoản các ban được dùng khi có sự cố.

### UC3. Tìm rủi ro trước khi mô phỏng

**Các bước:** ở bước cuối, bấm "Kiểm tra nhanh" hoặc "Phân tích rủi ro", đọc kết quả, bấm "Áp dụng" với cách sửa muốn dùng.

![Kiểm tra nhanh](images/10a-kiem-tra-nhanh.jpg)

**Nhận xét:** kế hoạch GDG đạt mọi tiêu chí trong 77% số lần thử. Tiêu chí yếu nhất là đúng giờ (79%). Hệ thống cũng cảnh báo 3 quầy check-in chỉ phục vụ khoảng 180 khách trước khai mạc trong khi dự kiến có 322.

![Phân tích rủi ro](images/10b-phan-tich-rui-ro.jpg)

**Nhận xét:** đây là phần hữu ích nhất về mặt ra quyết định:

- Rủi ro lớn nhất là người dẫn đến muộn. Loại bỏ được thì tỷ lệ đạt tăng từ 78% lên 96%.
- Mất Internet hội trường là đủ làm hỏng kế hoạch.
- Thêm quầy tea-break gần như không thay đổi gì, nên chưa cần làm. Biết việc **không** cần làm cũng có giá trị như biết việc cần làm.
- Khách đông hơn 50% thì chỉ còn 1% số lần đạt.

Con số 77% và 78% khác nhau vì hai phép thử có số lần chạy khác nhau (200 và 120).

### UC4. Bắt đầu mô phỏng

**Các bước:** chọn mức độ sự cố, bấm "Bắt đầu mô phỏng", đọc thời gian dự kiến, bấm "Chạy ngay" hoặc "Để sau".

![Cảnh báo thời gian](images/11-canh-bao-thoi-gian.jpg)

**Nhận xét:** thời gian được ước tính từ các lần chạy đã xong, không phải con số viết sẵn. Màn hình nói luôn giờ dự kiến có báo cáo và cho biết có thể đóng trang. Nếu đã đủ hai mô phỏng cùng lúc thì nút bị khóa và báo khi nào có chỗ.

### UC5. Theo dõi các ban AI làm việc

![Đang chạy](images/12-dang-chay.jpg)

*Ảnh này chụp ở chế độ kiểm thử (có dải đỏ "MODEL GIẢ") để minh họa thanh tiến độ và các nút điều khiển. Hội thoại trong ảnh không phải do AI tạo.*

**Nhận xét:** thanh tiến độ cho biết phần trăm và số phút còn lại. Người dùng có thể tạm dừng, chạy từng bước, tự thêm sự cố hoặc dừng hẳn.

![Các ban trao đổi](images/13-cac-ban-trao-doi.jpg)

**Nhận xét:** ảnh này là AI thật. Mỗi ban là một nút, tin nhắn chạy trên đường nối, mỗi tin tóm tắt trong một câu, bấm "Xem nguyên văn" để đọc đủ. Logistics hỏi HR còn ai trực được check-in, HR trả lời 6 quầy đang mở và có 6 người rảnh. Marketing có một lượt AI bị lỗi và hệ thống ghi rõ chứ không giấu.

![Sự cố](images/14-su-co.jpg)

**Nhận xét:** lúc 13:30, Chaos cho kỹ thuật viên duy nhất của hội trường nghỉ ốm cùng lúc màn hình LED hỏng. Hệ thống ghi "Khai mạc chưa thể bắt đầu" là sự cố kéo theo, nên thấy được quan hệ nguyên nhân và kết quả. Thanh ở dưới cho phép tua lại từng diễn biến.

### UC6. Đọc và tải báo cáo

![Kết luận](images/15-bao-cao-ket-luan.jpg)

**Nhận xét:** kết luận nằm ngay đầu trang, năm tiêu chí có đạt hay không đạt. Có nút tải Word và lưu PDF. Đoạn văn do AI viết có một lỗi gõ ("trễTheo"), chúng tôi giữ nguyên để phản ánh đúng đầu ra của AI.

![Phát hiện chính](images/16-phat-hien.jpg)

**Nhận xét:** phát hiện đáng chú ý nhất là tea-break chỉ còn 30 khách thay vì 275. Nguyên nhân là workshop trễ 20 phút nên kéo tới 15:55, đè lên giờ tea-break 15:35 đến 15:50. Đây là hậu quả dây chuyền khó thấy khi chỉ nhìn kế hoạch.

![Đề xuất cải thiện](images/17-nen-sua.jpg)

**Nhận xét:** đề xuất ghi rõ ban nào làm, làm gì và vì sao. Đề xuất số 4 cần đọc cẩn thận: AI cho rằng 300 phần không đủ, trong khi số liệu cho thấy còn thừa 240 phần vì khách bị kẹt ở workshop. Phần "Phát hiện chính" do code tính mới là kết luận đúng. Sau lần chạy này, chỉ dẫn cho AI đã được bổ sung lịch thật và hậu quả dây chuyền, nhưng chưa chạy lại bằng AI thật để xác nhận.

![Diễn biến sự cố](images/18-dien-bien.jpg)

**Nhận xét:** mỗi sự cố có giờ, nguyên nhân, trao đổi giữa các ban, cách xử lý và kết quả. Bấm "Xem lại đoạn này" để quay về đúng thời điểm đó.

![Hiệu quả xử lý](images/19-so-sanh.jpg)

**Nhận xét:** bảng này trả lời câu "các ban AI có giúp được gì không". Phút khách bị mất giảm từ 32.638 xuống 14.646, tức giảm khoảng 55%. Số phiên bị hủy giảm từ 3 xuống 1. Phiên trễ nhiều nhất tăng từ 5 lên 20 phút là do workshop vẫn diễn ra nhưng trễ 20 phút, còn khi không ai xử lý thì workshop và Slido bị hủy luôn.

![Lịch thực tế](images/20-lich.jpg)

**Nhận xét:** so lịch dự kiến với lịch diễn ra. Khai mạc bị hủy, workshop trễ và các phiên sau trễ theo.

![Rủi ro khác](images/21-rui-ro.jpg)

**Nhận xét:** cho biết kế hoạch chịu được bao nhiêu khách và thứ gì không thể thiếu.

![Các quyết định](images/22-quyet-dinh.jpg)

**Nhận xét:** 32 đề xuất, 16 bị chặn, mở ra xem được từng cái. Cuối trang ghi rõ giả định, số lần gọi AI và số lượt AI lỗi.

### UC7. Sửa kế hoạch, chạy lại và so sánh

**Các bước:** trong báo cáo bấm "Sửa kế hoạch, chạy lại", chỉnh kế hoạch, chạy. Lần mới gặp đúng các sự cố của lần trước. Về trang chủ, chọn hai lần rồi bấm so sánh.

![So sánh](images/30-so-sanh.jpg)

**Nhận xét:** hai lần trong ảnh dùng cùng kế hoạch, lần 2 có thêm sự cố một tình nguyện viên vắng, nên phút khách bị mất tăng từ 3.537 lên 4.611. Hệ thống nhận ra sự cố hai bên khác nhau và cảnh báo không nên kết luận về kế hoạch. Chúng tôi chưa có cặp "trước và sau khi sửa kế hoạch" bằng AI thật.

### UC8. Dùng trên điện thoại

![Điện thoại](images/31-dien-thoai.jpg)

**Nhận xét:** trang chủ, phần tạo kế hoạch và báo cáo dùng được trên điện thoại. Màn hình mạng AI nên xem trên máy tính vì có nhiều thông tin.

### Trường hợp ngoại lệ đã xử lý

| Tình huống | Hệ thống làm gì |
|---|---|
| Kế hoạch có lỗi | chỉ rõ chỗ sai, không cho chạy |
| Bấm nút chạy hai lần | chỉ tạo một lần chạy |
| Đủ hai mô phỏng cùng lúc | báo khoảng bao lâu nữa có chỗ |
| Đóng trang khi đang chạy | mô phỏng vẫn tiếp tục |
| AI đề xuất việc không khả thi | từ chối kèm lý do |
| AI không phản hồi hoặc lỗi | thử lại một lần, ghi lại lỗi; lỗi quá nhiều thì dừng và báo, không tự bịa hội thoại |
| Máy chủ tắt giữa chừng | đánh dấu bị ngắt, dữ liệu cũ vẫn xem được |
| Người khác mở mô phỏng của mình | chỉ xem được, không điều khiển được |

## 4. Kết quả chạy bằng AI thật

Lần chạy chính là GDG DevFest Hanoi 2026, mã `run-20261223-025647-35cb`.

| Chỉ số | Giá trị |
|---|---|
| Thời gian chạy | khoảng 17 phút |
| Số lần gọi AI | 74 (2 lượt lỗi) |
| Lượng chữ AI đọc và viết | 205.522 và 104.075 token |
| Tin nhắn giữa các ban | 23 |
| Đề xuất, bị chặn, được thực hiện | 32, 16, 16 |
| Sự cố, đã xử lý | 11, 10 |
| Kết quả | lệch kế hoạch: đạt 3 trong 5 tiêu chí |

Đã có 5 lần chạy bằng AI thật, dài từ 10 đến 24 phút. Hai lần đầu tiên (`run-20261223-011845-79e3` và `run-20261223-013250-3a24`) chạy trên phiên bản còn lỗi, **không nên lấy số liệu**.

## 5. Kiểm thử

| Loại | Kết quả |
|---|---|
| Kiểm thử máy chủ (mô phỏng, luật, AI giả, cơ sở dữ liệu, API) | 47 trên 47 đạt |
| Kiểm thử phần tính toán của giao diện | 15 trên 15 đạt |
| Kiểm thử trên trình duyệt, đi hết luồng sử dụng | 6 trên 6 đạt |

Các bài kiểm thử này dùng AI giả để không tốn lượt. Chúng chứng minh chương trình chạy đúng, không chứng minh AI ra quyết định tốt.

## 6. Những gì đã làm

- Hệ thống mô phỏng dùng được cho nhiều loại sự kiện, ba kịch bản mẫu, năm mẫu tạo nhanh.
- Các ban AI trao đổi trực tiếp với nhau, AI Chaos tạo sự cố từ điểm yếu của kế hoạch.
- Bước kiểm tra bằng luật và quy trình duyệt nhiều cấp.
- Kiểm tra nhanh, phân tích rủi ro, thử và áp dụng cách sửa.
- Màn hình theo dõi trực tiếp, xem lại, báo cáo tám phần, xuất Word và PDF, so sánh hai lần.
- Cơ sở dữ liệu SQLite, nhập tên người dùng, báo trước thời gian chạy, gói triển khai Docker.

## 7. Đánh giá

**Điểm mạnh**

- Không chỉ là các AI nói chuyện với nhau: quyết định của AI làm thay đổi thế giới mô phỏng và đo được hiệu quả.
- Kết luận có số liệu, truy ngược được tới từng tin nhắn.
- Chỉ ra được hậu quả dây chuyền và cả những việc chưa cần làm.

**Hạn chế**

- Kết quả phụ thuộc vào giả định. Tỷ lệ khách đến, thời gian phục vụ, sức chứa, ca trực và xác suất rủi ro là số nhóm tự đặt, chưa đối chiếu với số liệu thật sau sự kiện. Nên coi đây là công cụ tìm điểm yếu, không phải dự báo.
- AI có thể quyết định khác nhau giữa các lần. Mới có rất ít lần chạy thật nên chưa kết luận được về mặt thống kê.
- AI đôi khi diễn giải sai nguyên nhân, như ví dụ tea-break ở UC6.
- Chỉ mô phỏng được những loại sự cố có sẵn. Mất điện toàn khu hay mâu thuẫn giữa người với người thì chỉ được ghi chú.
- Mỗi lần chạy mất 10 đến 25 phút và phụ thuộc dịch vụ Mistral.
- Chưa có đăng nhập.

**Hướng phát triển:** chạy đủ bộ thí nghiệm đã thiết kế, đối chiếu với số liệu sự kiện thật, thêm loại sự cố, thêm đăng nhập.

**Về thí nghiệm:** đã thiết kế 9 trường hợp (C0 đến C7 và một kế hoạch cài sẵn 5 điểm yếu để xem hệ thống có tìm ra không). Tới lúc viết tài liệu mới có một lần chạy sớm cho C0 và C1. Vì vậy **không nên viết trong báo cáo rằng thí nghiệm đã hoàn thành**.

## 8. Gợi ý trình bày khi demo

1. Nhập tên, mở kịch bản GDG DevFest Hanoi 2026.
2. Bấm "Kiểm tra nhanh" rồi "Phân tích rủi ro", mất khoảng 1 đến 2 phút.
3. Bấm "Bắt đầu mô phỏng" để thấy cảnh báo thời gian, chạy thật.
4. Trong lúc chờ, mở lần chạy GDG đã xong trong lịch sử, bấm "Xem lại diễn biến" rồi "Phát lại".
5. Mở báo cáo, tập trung vào phát hiện tea-break và bảng hiệu quả xử lý.
