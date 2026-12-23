# Mã nguồn và ý tưởng từ bên ngoài

## Có dùng mã
- **OpenHarness** (HKUDS, <https://github.com/HKUDS/OpenHarness>), ghim commit `6007fcc371541e3d37fc617965378b532e194698`. Dùng như thư viện để chạy vòng lặp của từng AI. Giấy phép MIT theo thông tin gói cài đặt.
- **pi-mistral-subscription** v0.3.1 (5omeOtherGuy, MIT). Hai file `mistral-oauth.ts` và `type-guards.ts` trong `tools/mistral-login/` chép từ dự án này; giấy phép ở `tools/mistral-login/LICENSE`.
- Các thư viện trong `requirements.txt` và `frontend/package.json` theo giấy phép riêng của chúng.
- Phông chữ Be Vietnam Pro và Unbounded, phân phối qua Fontsource, giấy phép OFL-1.1.
- **GSAP** (hiệu ứng chuyển động), giấy phép miễn phí của GreenSock: <https://gsap.com/standard-license>. **Lucide** (biểu tượng), giấy phép ISC. **python-docx** (xuất Word), giấy phép MIT.

## Chỉ tham khảo ý tưởng, không chép mã
- **marshal-factory-v2** (Jan Marshal, MIT): cách tách vai trò với công cụ, bước kiểm tra trước khi thực hiện, màn hình theo dõi nhiều AI.
- **infinitary-apps** (Infinitary Labs, MIT): cách trình bày hội thoại của nhiều AI.
