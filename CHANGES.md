# Bản chuẩn hóa ngày 21/12/2026

## Mã nguồn

- Đã đối chiếu 42 ô trong 6 notebook với bản xuất Python từ Workspace trước khi dọn. Các ô khớp về nội dung sau khi chuyển định dạng. Giữ 6 notebook trong `databricks/notebooks`, bỏ bản Python trùng, 4 notebook đời trước và manifest của bản xuất. Cập nhật hướng dẫn trong 00 để trỏ đến Bronze v2 và đúng tên widget.
- Giữ một truy vấn đối chiếu trong `databricks/checks/05_Olist_Postgres.sql`. Cấu hình Job tập trung tại `databricks.yml`, chuyển sang Serverless, giữ lịch tạm dừng. Triển khai từ GitHub cần bật biến `DATABRICKS_DEPLOY_ENABLED`.
- Thay báo cáo thử nghiệm cũ, ảnh chụp đời trước và model nhị phân bằng tài liệu hiện hành, sơ đồ kiến trúc và số liệu có ghi phiên bản. Bản ZIP đầu vào vẫn giữ các tệp lịch sử.
- MLflow và báo cáo PostgreSQL cùng lưu mã lần chạy và phiên bản thư viện. Dashboard hiển thị thêm phiên bản XGBoost khi báo cáo có thông tin đó. Giữ cách chọn mô hình và ngưỡng hiện có.
- Thêm test kiểm tra cấu hình Job, thứ tự phụ thuộc, bộ notebook, mốc đối chiếu và giới hạn 45 ngày. Dữ liệu mẫu theo giờ trước đây quá ngắn để tạo đủ tập huấn luyện. Test mới kiểm tra cả trường hợp đủ và thiếu dữ liệu.

## Dùng bản ZIP mới trên máy đã chạy dự án

1. Giải nén ra thư mục riêng. Giữ nguyên thư mục cũ cùng `.git`, `.env`, 9 CSV và các volume Docker. Không giải nén chồng lên bản cũ vì các tệp đã bỏ sẽ còn sót lại.
2. Nếu chỉ chuẩn bị GitHub, dùng thư mục mới và kiểm tra `git status --short` trước khi commit. Với repo đã có lịch sử, nên chuyển thay đổi vào một nhánh của repo đó để giữ lịch sử.
3. Nếu chạy lại tại máy cá nhân, sao chép riêng `.env` và 9 CSV từ bản cũ. Không chạy đồng thời hai bộ Compose vì trùng tên container và cổng. Docker Compose có thể dùng bộ volume khác khi thư mục đổi tên. Muốn giữ dữ liệu cũ, kiểm tra tên project bằng `docker compose ls` và dùng đúng tên đó với tùy chọn `-p` cho cả hai lệnh Compose. Không xóa volume.
4. Bản ZIP chỉ thay đổi mã nguồn. Job trong Workspace và các container hiện hành không tự cập nhật.
