BÀI BÁO EMUKEY - MÃ LATEX BẢN CUỐI (12 trang, mẫu SSRC / IEEEtran)

Biên dịch
  xelatex main.tex
  xelatex main.tex
Đã kiểm tra với XeLaTeX (TeX Live 2023), font TeX Gyre Termes. Trên Overleaf chọn Compiler = XeLaTeX.
Nếu dùng pdfLaTeX, tệp tự chuyển sang gói vietnam như mẫu gốc.

Cấu trúc
  main.tex          nội dung bài (mọi bảng, công thức, sơ đồ TikZ Hình 1-2)
  IEEEtran.cls      lớp IEEEtran V1.8b
  figs/             Hình 3-5 (PDF vector, sinh từ dữ liệu thô)
  phan_tich/        kịch bản tính lại và vẽ hình (đường dẫn dữ liệu trong script cần sửa theo máy)
    e03_mech.py, e03_mech_runs.csv      cơ chế từ chối theo 72 lượt HN
    hn_latency.py, hn_latency.csv       thời gian phản hồi trung bình từng lượt HN
    s2c.py, hn_sign_to_check.csv        thời gian ký-kiểm tra so với thời gian sống token (HN)
    figs.py                             vẽ Hình 3 (tradeoff) và Hình 5 (poll_phase)
    xexp.py, xexp_runs.csv              gộp HN, ĐC, RPC, ĐN và vẽ Hình 4 (crossexp);
                                        bỏ S2/S3 của e09 (N=32/128 đợt 2, thay bằng e14), còn 121 khối
    r7_recompute.py, r7_summary.py, r7_per_run.csv   tính lại đợt 3 từ dữ liệu thô
    e07_recompute.py, e07_recomputed.csv             KHỐI theo mốc áp dụng và mốc hoàn tất

Tên thí nghiệm trong bài -> gói dữ liệu và thư mục bên trong
  Đợt 1 (11/2026)
    CN, HN, TH1, RB   EmuKey_Review5_Closure_20261114.zip -> inputs/EmuKey_Final_Validation_20261114.zip
                      (invariants/, e03-abba/, e02-revoke-under-load/, deadline/)
    TH2               EmuKey_Review5_Closure_20261114.zip: e02c-valid-old-token/
    PH                BlockchainDemo_ReviewerFollowup_20261112-2051.zip (đã có trong git)
  Đợt 2 (03-04/12/2026)
    ĐC 2x2, gas       EmuKey_Review6_P1_20261204.zip: e04-central-2x2/, e04b-write-cost/
    TC                EmuKey_Review6_P1_20261204.zip: e05-contention/
    RPC               EmuKey_Review6_P1_20261204.zip: e06-rpc-delay/
    KHỐI              EmuKey_Review6_P2P3_20261204.zip: e07-block-interval/
    TH3               EmuKey_Review6_P2P3_20261204.zip: e08-revocation-probe/
                      (bảng trong bài dùng e08-analysis-r2/ trong ..._addendum.zip)
    ĐN phân bố đều    EmuKey_Review6_P2P3_20261204.zip: e09-workload/ (chỉ dùng S1)
    Slither           EmuKey_Review6_P2P3_20261204.zip: e11-slither/
  Đợt 3 (04-05/12/2026)
    ĐC 2x3            EmuKey_Review7_20261205.zip: e12-central-2x3/
    ĐN T=3 s          EmuKey_Review7_20261205.zip: e13-token-lifetime/
    ĐN N=32/64/128    EmuKey_Review7_20261205.zip: e14-concurrency/
    ĐN 100 giấy phép  EmuKey_Review7_20261205.zip: e16-license-count/
  Ghi chú sai lệch: deviations.md trong ..._addendum.zip (đợt 2) và trong EmuKey_Review7_20261205.zip (đợt 3)
