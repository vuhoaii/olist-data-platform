# Olist · Phân tích đơn hàng và dự đoán giao trễ

Dự án xử lý 9 tệp CSV của [Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) trên PostgreSQL và Databricks. Câu hỏi chính là đơn hàng nào có nguy cơ giao trễ dựa trên thông tin tại thời điểm mua.

![Sơ đồ hai luồng xử lý Olist](docs/architecture.png)

| Chỉ tiêu trên bộ dữ liệu gốc | Kết quả |
|---|---:|
| Tổng đơn hàng | 99.441 |
| Đơn đã giao có đủ ngày thực tế và ngày hẹn | 96.470 |
| Đơn giao trễ | 6.534 |
| Tỷ lệ giao trễ trên đơn có nhãn | 6,77% |
| Tổng tiền hàng và vận chuyển của đơn đã giao | 15.419.773,75 BRL |

Mỗi đơn chỉ xuất hiện một lần trong bảng đơn hàng. Hệ thống gộp các mặt hàng theo mã đơn trước khi tính tiền. Đơn giao trong ngày hẹn được tính là đúng hạn. Nhãn của đơn thiếu thông tin là NULL. Tổng tiền trên gồm phí vận chuyển và chưa điều chỉnh hoàn trả.

## Chạy trên máy cá nhân

### 1. Chuẩn bị

- Cài Docker Desktop. Mở PowerShell trong thư mục chứa `docker-compose.yml`.
- Đặt 9 CSV gốc vào `data/raw/` và giữ tên tệp như [danh sách nguồn](src/pipelines/load_bronze.py). Dữ liệu và mật khẩu được lưu riêng trên máy.
- Với bản cài đặt mới, tạo `.env` bằng lệnh bên dưới rồi thay toàn bộ giá trị mẫu. Nếu đã có `.env`, dùng lại cấu hình tương ứng với các volume hiện có.

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

### 2. Khởi động và chạy DAG

```powershell
docker compose up -d --build
docker compose -f docker-compose.airflow.yml up -d
docker ps -a
```

Mở [Airflow](http://localhost:8081) bằng tài khoản `admin` và mật khẩu trong `AIRFLOW_ADMIN_PASSWORD`. Bật DAG `olist_medallion_pipeline`. Kiểm tra lượt chạy hiện có trước khi bấm Trigger để tránh chạy lặp. DAG có lịch hằng ngày khi được bật.

1. `refresh_and_validate_atomically` nạp lại Bronze, chuẩn hóa Silver, tạo Gold và chạy các kiểm tra chất lượng trong một giao dịch PostgreSQL. Khi giao dịch thành công, kết quả ML hiện hành của dữ liệu cũ được gỡ khỏi dashboard.
2. `evaluate_historical_ml` đối chiếu nhãn Gold, huấn luyện, ghi MLflow và cập nhật báo cáo trong PostgreSQL. Nếu bước ML lỗi, phần Gold đã commit vẫn còn. Có thể chạy lại riêng bước ML.

Mở [Streamlit](http://localhost:8501) và bấm **Làm mới**. [Adminer](http://localhost:8080) dùng máy chủ `postgres` trên mạng Docker. Máy cá nhân truy cập PostgreSQL qua `127.0.0.1:5433`. Dịch vụ Airflow có thể mất thời gian cài thư viện lần đầu.

### 3. Chạy bằng Python khi cần kiểm tra riêng

Dùng Python 3.12 và PostgreSQL đã khởi động. Tránh chạy đồng thời với DAG. Lệnh `run_pipeline` nạp lại toàn bộ dữ liệu. Nếu Gold đã hợp lệ và chỉ cần huấn luyện, bỏ qua lệnh này.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-ml.txt
.\.venv\Scripts\python.exe -m src.pipelines.run_pipeline
.\.venv\Scripts\python.exe -m src.ml.run
```

## Databricks

Xem [hướng dẫn notebook, Job và đối chiếu dữ liệu](databricks/README.md). Dùng 00 để chuẩn bị Volume, sau đó chạy 01 → 02 → 04 → 03. Notebook 05 đối chiếu riêng với bản PostgreSQL đã xuất. Streamlit đọc PostgreSQL. Hai môi trường lưu dữ liệu và MLflow độc lập.

## Đánh giá giao trễ

Bốn nhóm 4, 16, 24 và 28 đặc trưng được thử với ba cấu hình mỗi nhóm. Dữ liệu sắp theo thời gian mua. Trước mỗi mốc 40%, 60%, 80%, các đơn trong 45 ngày cuối và các đơn chưa có kết quả giao tại mốc đó được loại khỏi giai đoạn tương ứng.

Hệ thống dùng tập riêng để hiệu chỉnh xác suất. Tập validation quyết định mô hình theo average precision và ngưỡng theo F1 có trọng số. Tập test chỉ dùng để báo cáo. Chỉ khi average precision cao hơn và Brier thấp hơn mô hình hằng trên validation, hệ thống mới lưu dự đoán từng đơn.

- `ml.evaluation_runs` lưu lịch sử đánh giá. `ml.current_evaluation` giữ báo cáo hiện hành.
- `ml.historical_predictions` chứa dự đoán lịch sử của lần đạt tiêu chí hiện hành. Bộ lọc năm trên Streamlit chỉ lọc các dòng dự đoán, không thay đổi điểm toàn tập test.
- MLflow lưu trong `artifacts/mlruns_windows` hoặc `artifacts/mlruns_linux`. Tránh di chuyển kho MLflow giữa hai hệ điều hành.
- Mô hình chỉ phục vụ nghiên cứu. Cần kiểm tra thêm trên một kỳ dữ liệu độc lập trước khi dùng cho vận hành. Xem [kết quả và giới hạn](docs/VERIFICATION.md).

## Kiểm thử và GitHub

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -q
```

Test tích hợp SQL chỉ chạy khi đặt `TEST_DATABASE_URL` trỏ đến một **database thử nghiệm riêng có tên kết thúc bằng _test**. Các test này xóa và tạo lại schema Bronze, Silver, Gold trong database thử nghiệm. Workflow [CI](.github/workflows/ci.yml) dùng PostgreSQL 15 riêng cho test. Triển khai Databricks mặc định tắt.

Trước khi đẩy code, kiểm tra `git status --short` và `git diff --cached --name-only`. Giữ `.env`, dữ liệu gốc, nhật ký, mô hình và thông tin xác thực ngoài Git. Giấy phép mã nguồn ở [LICENSE.txt](LICENSE.txt). Dữ liệu tuân theo điều kiện của nguồn Olist.
