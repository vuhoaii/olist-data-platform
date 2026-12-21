# Kết quả kiểm tra bản mã nguồn

Ngày 21/12/2026. Toàn bộ thử nghiệm dưới đây chạy trong môi trường tách biệt với máy Windows và Workspace của chủ dự án.

| Phép kiểm tra | Kết quả |
|---|---|
| Ruff | Đạt |
| Pytest | 50 đạt, không bỏ qua test nào, gồm 16 test tích hợp SQL |
| Dữ liệu gốc | SHA-256 của cả 9 CSV khớp [SOURCE_AUDIT.json](SOURCE_AUDIT.json) |
| Nạp lại PostgreSQL 16.2 | 99.441 đơn, 16 kiểm tra chất lượng đạt ngưỡng |
| Nhãn giao hàng | 96.470 đơn đánh giá được, 6.534 đơn trễ |
| So sánh 05 | 7 nhóm PostgreSQL khớp mốc chạy thử Spark tại máy kiểm thử |
| ML | xgb_28 vượt tiêu chí validation, ghi 19.294 dự đoán vào PostgreSQL |
| Streamlit AppTest | Mở được toàn bộ dữ liệu và chọn từng năm 2016, 2017, 2018 |

## Diễn giải

Có 8 đơn đã giao thiếu thông tin ngày giao và 6 đơn ở trạng thái khác nhưng có ngày giao. Mỗi quy tắc cho phép tối đa 99 dòng trên bộ dữ liệu này. Kiểm tra cấu trúc yêu cầu 0 lỗi.

Ở lần chạy lại, tập test có 674 đơn trễ. Mô hình phát hiện 331 đơn, bỏ sót 343 đơn và báo nhầm 3.156 đơn. Precision là 9,49% và recall là 49,11%. Average precision đạt 0,0838 so với 0,0349 của mốc tham chiếu. Brier đạt 0,0352, cao hơn 0,0337 của mốc tham chiếu. Kết quả chỉ dùng cho đánh giá lịch sử.

Môi trường thử dùng Python 3.12.16, pandas 2.2.3, NumPy 2.3.5, scikit-learn 1.8.0, xgboost-cpu 3.1.3 và mlflow-skinny 2.22.0. Notebook 03 dùng xgboost-cpu 2.1.4. Lần demo cũ trên Streamlit phát hiện 347 đơn và báo nhầm 3.446 đơn. Không trộn kết quả khác lần chạy. Chưa cô lập nguyên nhân của chênh lệch. Dùng mã lần chạy cùng phiên bản thư viện khi so sánh.

## Giới hạn

- PostgreSQL chạy trực tiếp trên máy kiểm thử. Cấu hình Docker và CI dùng PostgreSQL 15. Đã đọc và kiểm tra cấu trúc YAML cùng đường dẫn task, chưa khởi chạy Docker, Airflow, GitHub Actions hoặc Databricks CLI từ lần đóng gói này.
- Kết quả Spark tham chiếu dùng dữ liệu Parquet mô phỏng bảng cloud. Bản xuất notebook không lưu output. Cần lưu kết quả 05 trong Workspace để xác nhận riêng trạng thái Delta hiện tại.
- MLflow và PostgreSQL ghi độc lập. Một lượt MLflow có thể tồn tại khi giao dịch cơ sở dữ liệu sau đó thất bại. Dùng báo cáo hiện hành trong PostgreSQL để đối chiếu với Streamlit.
