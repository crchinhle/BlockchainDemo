# Dữ liệu thực nghiệm của bài EmuKey

Các gói dưới đây chứa nhật ký thô, bảng theo lượt và kịch bản tái tạo. Bài báo ghi rằng dữ liệu có thể yêu cầu qua email tác giả liên hệ.

## Gói đã có trong git

| Tệp | Kích thước (byte) | Nội dung |
|---|---:|---|
| BlockchainDemo_ReviewerFollowup_20261112-2051.zip | 4.507.485 | PH (pha thu hồi), đợt 1 |
| BlockchainDemo_Evidence_20261112-092156.zip | 4.363.418 | Gói bằng chứng ngày 12/11/2026 |
| EmuKey_E01_20261113.zip | 18.438.177 | Thí nghiệm E01 ngày 13/11/2026 |
| PhuLuc_DuLieu_EmuKey.zip | 8.631.082 | Phụ lục dữ liệu |
| ket-qua-chuong-3-20261111-162031.zip | 4.007 | Kết quả chương 3 ngày 11/11/2026 |
| ket-qua-thu-hoi-20261111-165156.zip | 51.452 | Kết quả thu hồi ngày 11/11/2026 |
| ket-qua-thu-hoi-20261111-165343.zip | 51.515 | Kết quả thu hồi ngày 11/11/2026 |

## Gói chưa đưa lên git

`.gitignore` có quy tắc `*.zip`, và hai gói vượt giới hạn 100 MB mỗi tệp của GitHub. Các gói này nằm ở thư mục gốc dự án trên máy tác giả.

| Tệp | Kích thước (byte) | SHA-256 | Thí nghiệm trong bài |
|---|---:|---|---|
| EmuKey_Review5_Closure_20261114.zip | 147.944.007 | 43f87562b51ce018bae12f2aa3a3a2d55eb4d899caef223d7543d9342046f4cf | Đợt 1: CN, HN, TH1, RB (trong `inputs/EmuKey_Final_Validation_20261114.zip`), TH2 |
| EmuKey_Review6_P1_20261204.zip | 72.741.148 | cfd37460eb761a57ad1a024862472e490471f695d2b23e8c2212bb32f837031e | Đợt 2: ĐC 2×2, gas, TC, RPC |
| EmuKey_Review6_P2P3_20261204.zip | 63.362.441 | 993fabf7df11aee362d8570b1175f7bb33c25797cc9af44b6d3d2cd9fbfd1cd2 | Đợt 2: KHỐI, TH3, ĐN phân bố đều, Slither |
| EmuKey_Review6_P2P3_20261204_addendum.zip | 150.835 | da86ff18a48157b364f741db57b26d7749399010d7b350f689bd8f143ab256fd | Đợt 2: phân tích TH3 đã sửa (`e08-analysis-r2/`), ghi chú sai lệch |
| EmuKey_Review7_20261205.zip | 145.989.204 | d571c6100f7f6b884940885edaed4b345d7b79b9f2ade6f765dbee8594bad34e | Đợt 3: ĐC 2×3, T = 3 s, N = 32/64/128, 100 giấy phép |

Kiểm tra tính toàn vẹn: `certutil -hashfile <tệp> SHA256` (Windows) hoặc `sha256sum <tệp>`, so với cột SHA-256. Mỗi gói còn có tệp `*.verification.json` đi kèm trong git.

Ánh xạ chi tiết từ từng thí nghiệm tới thư mục bên trong gói: `latex/README.txt`.
