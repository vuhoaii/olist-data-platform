# Databricks · Quy trình Olist

Dùng cùng một Unity Catalog cho cả sáu notebook. Mặc định là `workspace`. Nếu workspace đã có Job chạy thành công, có thể giữ nguyên Job đó. Giải nén mã nguồn trên máy sẽ không đổi cấu hình trên cloud.

## Thứ tự và dữ liệu

| Khi chạy | Notebook | Chức năng |
|---|---|---|
| Chuẩn bị riêng | [00_Olist_Setup](notebooks/00_Olist_Setup.ipynb) | Tạo Volume và kiểm tra 9 CSV đã tải vào `/Volumes/workspace/olist/olist_data/`. |
| bronze | [01_Olist_Bronze_v2](notebooks/01_Olist_Bronze_v2.ipynb) | Nạp đơn bằng Auto Loader khi chưa có bảng. Đọc 8 tệp còn lại theo lô. |
| silver | [02_Olist_Silver](notebooks/02_Olist_Silver.ipynb) | Tạo dữ liệu đơn và lịch, tính nhãn giao trễ theo ngày. |
| gold | [04_Olist_Gold_v2](notebooks/04_Olist_Gold_v2.ipynb) | Kiểm tra khóa và quan hệ. Tạo 7 bảng trong `gold_olist_v2`, giữ nguyên `gold_db`. |
| mlflow | [03_Olist_MLflow](notebooks/03_Olist_MLflow.ipynb) | Đọc Gold và tọa độ Bronze. Khi đạt tiêu chí, ghi dự đoán vào `gold_olist_v2.ml_historical_predictions`. |
| Đối chiếu riêng | [05_Olist_Check_Ready](notebooks/05_Olist_Check_Ready.ipynb) | So số dòng và mã băm của các trường được chọn với bản PostgreSQL đã xuất. |

Phiên bản này dành cho bộ dữ liệu Olist gốc. Bronze kiểm tra dữ liệu đã nạp và có thể dừng khi phát hiện tệp đơn hàng bổ sung. Các bước Silver và Gold giữ bảng khớp, dừng khi nội dung khác dự kiến. Tránh xóa checkpoint hoặc tự ghi đè bảng để xử lý lỗi. Mỗi lần chạy ML có mã riêng. Khi truy vấn dự đoán, lọc theo `model_run_id` của lần cần đánh giá.

## Lấy lại mốc đối chiếu PostgreSQL

Notebook 05 lưu sẵn mốc ngày 21/12/2026. Khi dữ liệu thay đổi, chạy từ thư mục gốc trên máy có container `olist_postgres`. Thay tên người dùng và database nếu đã tùy chỉnh.

```powershell
Get-Content -Raw .\databricks\checks\05_Olist_Postgres.sql | docker exec -i olist_postgres psql -X -qAt -v ON_ERROR_STOP=1 -U olist_user -d olist
```

Dán JSON vào biến `pg_json` ở ô Python đầu tiên rồi chạy 05. Kết quả `CHECK OK` xác nhận các trường đã chọn của 7 nhóm. Chẳng hạn, nhóm sản phẩm chỉ so mã sản phẩm. Kết quả này không xác nhận dự đoán ML giống nhau hoặc mọi cột đều trùng.

## Quản lý Job

[databricks.yml](../databricks.yml) là cấu hình duy nhất trong repo. Chuỗi task dùng Serverless, cho phép một lượt chạy đồng thời và giữ lịch 02 giờ sáng tại Việt Nam ở trạng thái PAUSED. Thay catalog bằng biến môi trường `BUNDLE_VAR_olist_catalog` nếu cần. Notebook 00 và 05 dùng cùng catalog khi chạy thủ công.

Nếu dùng Databricks CLI đã xác thực, kiểm tra cấu hình bằng `databricks bundle validate -t dev`. Kiểm tra đích trước khi triển khai. Một Job tạo bằng giao diện có thể tồn tại song song với Job do bundle quản lý. Nếu cần quản lý Job có sẵn, xác nhận đúng ID và liên kết tài nguyên trước khi deploy để tránh tạo bản thứ hai.

GitHub Actions chỉ triển khai sau khi test qua trên push vào main, biến repository `DATABRICKS_DEPLOY_ENABLED` bằng `true` và hai secrets `DATABRICKS_HOST`, `DATABRICKS_TOKEN` đã cấu hình. Không cần biến cluster ID của bản cũ.
