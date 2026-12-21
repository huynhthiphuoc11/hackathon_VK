# GreenBridge · Green Time Pass

Ứng dụng thử nghiệm vé hồ bơi sau khi trả phòng tại Jeju. Nhóm có thể chạy mô phỏng ngay hoặc dùng cổng nhân viên để phát triển nghiệp vụ theo vai trò.

## Chạy nhanh trên Windows

Dùng Python 3.11. Mở PowerShell trong thư mục chứa tệp này và chạy lần lượt các lệnh sau.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn green_time_pass.sandbox:app --host 127.0.0.1 --port 8768
```

## Chạy nhanh trên macOS hoặc Linux

```bash
python3.11 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn green_time_pass.sandbox:app --host 127.0.0.1 --port 8768
```

Mở [mô phỏng](http://127.0.0.1:8768/) và chọn **Chạy mẫu 17 khách**. Kết quả dự kiến là 17 lượt vào, 536.000 ₩ doanh thu và chênh lệch đóng góp từ vé 40.000 ₩ sau chi phí thêm. Chọn **Làm lại** để đặt vé thủ công, thử thanh toán, quét QR và hoàn tiền.

Các kết nối điện, khách sạn, thanh toán và thông báo đều được mô phỏng nội bộ. Không cần khóa API. Chỉ chạy mô phỏng trên máy cá nhân vì mọi người truy cập dùng chung một phiên không đăng nhập.

## Cổng nhân viên và kiểm thử

Dừng máy chủ bằng Ctrl+C hoặc mở terminal khác trong thư mục dự án. Trên Windows dùng các lệnh dưới đây. Trên macOS hoặc Linux thay `.\.venv\Scripts\python.exe` bằng `.venv/bin/python`.

```powershell
.\.venv\Scripts\python.exe -m unittest green_time_pass.test_live green_time_pass.test_sandbox -v
.\.venv\Scripts\python.exe -m uvicorn green_time_pass.live:app --host 127.0.0.1 --port 8767
```

Mở [cổng nhân viên](http://127.0.0.1:8767/) và tạo tài khoản quản lý trên máy của bạn. Vào **Nhân sự** để tạo tài khoản kỹ thuật, lễ tân và nhân viên hồ. Cổng này dùng giờ Jeju và cơ sở dữ liệu riêng.

## Cấu trúc mã trong `green_time_pass/`

| Tệp | Phạm vi |
|---|---|
| `domain.py`, `operations.py` | Điều kiện mở bán, phân nhóm, lịch điện và vé |
| `live.py`, `storage.py`, `portal/` | API nhân viên và khách, tài khoản, SQLite và giao diện |
| `sandbox.py`, `lab/` | Dịch vụ giả lập và giao diện trình diễn |
| `static/style.css` | Kiểu giao diện dùng chung |
| `test_live.py`, `test_sandbox.py` | Kiểm thử với dữ liệu tạm |

SQLite tự tạo khi chạy. Không đưa cơ sở dữ liệu, mật khẩu hoặc tệp cấu hình riêng lên Git. Khi chia sẻ phiên bản mới, dùng các tệp đã theo dõi bằng Git để tránh đưa dữ liệu cục bộ vào ZIP.
