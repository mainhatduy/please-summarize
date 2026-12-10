# ☰ Kinh Dịch

| Lệnh | Mô tả |
|---|---|
| `.rutque <câu hỏi>` (`.rq`, `.kinhdich`) | Rút 1 trong 64 quẻ và luận giải |
| `.luachon <câu hỏi và các lựa chọn>` (`.lc`, `.chon`) | Kinh Dịch chọn giúp đúng 1 lựa chọn |
| `.thongke_kinhdich [@user]` (`.tk_kd`) | Tổng hợp mọi lần gieo quẻ / tarot / xin keo / vận may trong ngày của 1 người |

- Dữ liệu 64 quẻ ở `hexagrams.py`; chi tiết quẻ được tải thêm từ dich.kabala.vn khi luận giải.
- `.thongke_kinhdich` đọc lại tin nhắn kết quả của bot trong ngày (xem `_RESULT_MARKERS` trong `cog.py`).
  Nếu đổi tiêu đề tin nhắn của các feature bói toán, nhớ cập nhật danh sách này.
