"""Olist Delivery Intelligence - dashboard Streamlit (giao diện sáng, xanh navy và đỏ cảnh báo).

Chạy local:  streamlit run app.py
Dữ liệu:     gold.fact_orders (một dòng một đơn), gold.dim_customer, gold.dim_date.
"""
import logging
import os

import pandas as pd
import plotly.express as px
import streamlit as st
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL

logger = logging.getLogger(__name__)

# ============================ CẤU HÌNH ============================
st.set_page_config(page_title="Olist Delivery Intelligence", page_icon="📦", layout="wide")

RED = "#B42318"
NAVY = "#254E70"
BORDER = "#DCE3EC"
TEXT = "#1F2937"
MUTED = "#526174"

# Dữ liệu Olist gốc dùng BRL (Real Brazil).
CURRENCY_SYMBOL = "R$"

# Ngưỡng tối thiểu để một tháng / một bang được hiển thị (tránh tỷ lệ nhiễu do mẫu quá nhỏ).
MIN_ORDERS_PER_MONTH = 100
MIN_ORDERS_PER_STATE = 200

st.markdown(
    f"""
<style>
.stApp {{ background-color: #F3F6FA; color: {TEXT}; }}
.block-container {{ max-width: 1550px; padding-top: 2rem; padding-bottom: 2rem; }}
.dashboard-title {{ font-size: 2rem; font-weight: 750; color: {TEXT};
    margin: .15rem 0 .2rem; line-height: 1.25; }}
.dashboard-title span {{ color: {NAVY}; }}
.dashboard-subtitle {{ color: {MUTED}; margin-bottom: 1rem; font-size: 1rem; }}
.kpi-card {{ background: #FFFFFF; border: 1px solid {BORDER}; border-radius: 12px;
    box-shadow: 0 2px 6px rgba(31,41,55,.05); min-height: 120px; padding: 18px 16px;
    display: flex; flex-direction: column; justify-content: center; text-align: left; }}
.kpi-label {{ color: {MUTED}; font-size: .9rem; font-weight: 550; margin-bottom: .5rem; }}
.kpi-value {{ font-size: clamp(1.35rem, 2vw, 2rem); color: {TEXT};
    font-weight: 750; letter-spacing: -.025em; line-height: 1.2; }}
.kpi-card.late .kpi-value {{ color: {RED}; }}
.st-key-panel_trend, .st-key-panel_state, .st-key-panel_days, .st-key-panel_top_late {{
    background: #FFFFFF !important; border: 1px solid {BORDER} !important;
    border-radius: 12px !important; box-shadow: 0 2px 6px rgba(31,41,55,.05);
    padding: .9rem 1rem !important; }}
.panel-heading {{ color: {TEXT}; font-size: 1.05rem; font-weight: 700; margin: 0 0 .3rem; }}
.panel-note {{ color: {MUTED}; font-size: .85rem; margin: 0 0 .55rem; }}
</style>
""",
    unsafe_allow_html=True,
)


# ======================== DATABASE & CACHE ========================
@st.cache_resource(show_spinner=False)
def get_engine():
    load_dotenv()
    user = os.getenv("POSTGRES_USER")
    password = os.getenv("POSTGRES_PASSWORD")
    database = os.getenv("POSTGRES_DB")
    if not user or not password or not database:
        raise RuntimeError("Thiếu POSTGRES_USER, POSTGRES_PASSWORD hoặc POSTGRES_DB trong file .env")
    db_url = URL.create(
        "postgresql+psycopg2",
        username=user,
        password=password,
        host=os.getenv("DB_HOST", "127.0.0.1"),
        port=int(os.getenv("DB_PORT", "5433")),
        database=database,
    )
    return create_engine(db_url, pool_pre_ping=True)


# Điều kiện lọc năm dùng chung. year = NULL nghĩa là "tất cả các năm".
YEAR_FILTER = "(CAST(:year AS INT) IS NULL OR d.year = CAST(:year AS INT))"
BASE_FROM = """
    FROM gold.fact_orders f
    JOIN gold.dim_date d ON d.date_key = f.order_date_key
"""
# Đơn delivered có đủ ngày giao thực tế và dự kiến mới đánh giá được trễ/đúng hạn.
DELIVERED_COUNT = "COUNT(*) FILTER (WHERE f.is_late IS NOT NULL)"
LATE_RATE = f"100.0 * COUNT(*) FILTER (WHERE f.is_late IS TRUE) / NULLIF({DELIVERED_COUNT}, 0)"


@st.cache_data(ttl=300, show_spinner=False)
def load_years():
    sql = text(
        "SELECT DISTINCT d.year FROM gold.fact_orders f "
        "JOIN gold.dim_date d ON d.date_key = f.order_date_key ORDER BY 1"
    )
    with get_engine().connect() as conn:
        return [int(y) for y in pd.read_sql(sql, conn)["year"]]


@st.cache_data(ttl=300, show_spinner="Đang đọc dữ liệu từ PostgreSQL...")
def load_dashboard_data(year):
    """Chỉ đọc, không ghi vào Data Warehouse. year=None nghĩa là tất cả các năm."""
    queries = {
        "kpis": f"""
            SELECT
                COUNT(*) AS total_orders,
                SUM(f.items_value + COALESCE(f.freight_value, 0))
                         FILTER (WHERE f.order_status = 'delivered') AS delivered_revenue,
                AVG(f.delivery_days) FILTER (WHERE f.order_status = 'delivered') AS avg_delivery_days,
                {LATE_RATE} AS late_rate
            {BASE_FROM}
            WHERE {YEAR_FILTER}
        """,
        "monthly": f"""
            SELECT DATE_TRUNC('month', d.full_date)::DATE AS month,
                   {DELIVERED_COUNT} AS delivered_orders,
                   {LATE_RATE} AS late_rate
            {BASE_FROM}
            WHERE {YEAR_FILTER}
            GROUP BY 1
            HAVING {DELIVERED_COUNT} >= {MIN_ORDERS_PER_MONTH}
            ORDER BY 1
        """,
        "state": f"""
            SELECT c.customer_state AS state,
                   {DELIVERED_COUNT} AS delivered_orders,
                   {LATE_RATE} AS late_rate
            {BASE_FROM}
            JOIN gold.dim_customer c ON c.customer_id = f.customer_id
            WHERE {YEAR_FILTER}
            GROUP BY 1
            HAVING {DELIVERED_COUNT} >= {MIN_ORDERS_PER_STATE}
            ORDER BY late_rate DESC
            LIMIT 10
        """,
        "days": f"""
            SELECT LEAST(FLOOR(f.delivery_days)::INT, 60) AS delivery_days,
                   COUNT(*) AS order_count
            {BASE_FROM}
            WHERE f.order_status = 'delivered' AND f.delivery_days IS NOT NULL AND {YEAR_FILTER}
            GROUP BY 1
            ORDER BY 1
        """,
        "top_late": f"""
            SELECT f.order_id, f.days_overdue, f.delivery_days,
                   f.items_value + COALESCE(f.freight_value, 0) AS order_value
            {BASE_FROM}
            WHERE f.is_late IS TRUE AND {YEAR_FILTER}
            ORDER BY f.days_overdue DESC, f.order_id
            LIMIT 10
        """,
    }
    with get_engine().connect().execution_options(isolation_level="READ COMMITTED") as conn:
        with conn.begin():
            # Shared lock coordinates with the atomic publisher, preventing mixed releases.
            conn.exec_driver_sql("SELECT pg_advisory_xact_lock_shared(20261205)")
            result = {name: pd.read_sql(text(sql), conn, params={"year": year}) for name, sql in queries.items()}
            if conn.exec_driver_sql("SELECT to_regclass('ml.historical_predictions') IS NOT NULL").scalar():
                result["evaluation"] = pd.read_sql(text("""SELECT p.* FROM ml.historical_predictions p
                    JOIN gold.fact_orders f USING(order_id) JOIN gold.dim_date d ON f.order_date_key=d.date_key
                    WHERE (CAST(:year AS INT) IS NULL OR d.year=CAST(:year AS INT))
                    ORDER BY late_probability DESC"""), conn, params={"year": year})
            else:
                result["evaluation"] = pd.DataFrame()
            result["ml_report"] = None
            if conn.exec_driver_sql("SELECT to_regclass('ml.current_evaluation') IS NOT NULL").scalar():
                result["ml_report"] = conn.exec_driver_sql("SELECT report FROM ml.current_evaluation").scalar()
            return result


# ========================== HIỂN THỊ ==============================
def money(value, decimals=0):
    if pd.isna(value):
        return "N/A"
    v = float(value)
    return f"{CURRENCY_SYMBOL}{v:,.{decimals}f}"


def kpi_card(label, value):
    card_class = "kpi-card late" if label == "Tỷ lệ giao trễ" else "kpi-card"
    st.markdown(
        f'<div class="{card_class}"><div class="kpi-label">{label}</div>'
        f'<div class="kpi-value">{value}</div></div>',
        unsafe_allow_html=True,
    )


def chart_layout(fig, height=330):
    fig.update_layout(
        template="plotly_white",
        height=height,
        margin=dict(t=16, b=52, l=55, r=22),
        paper_bgcolor="#FFFFFF",
        plot_bgcolor="#FFFFFF",
        font=dict(color=TEXT, size=13),
        showlegend=False,
        hoverlabel=dict(bgcolor="#FFFFFF", font_color=TEXT),
    )
    fig.update_xaxes(
        tickfont=dict(color=MUTED, size=12), title_font=dict(color=TEXT, size=13),
        showgrid=False, automargin=True, zeroline=False,
    )
    fig.update_yaxes(
        tickfont=dict(color=MUTED, size=12), title_font=dict(color=TEXT, size=13),
        gridcolor="#E4E9F0", zeroline=False, automargin=True,
    )
    return fig


def panel(key, title, note=None):
    container = st.container(key=key, border=True)
    with container:
        st.markdown(f'<div class="panel-heading">{title}</div>', unsafe_allow_html=True)
        if note:
            st.markdown(f'<div class="panel-note">{note}</div>', unsafe_allow_html=True)
    return container


st.markdown(
    '<div class="dashboard-title"><span>Olist Delivery</span> Intelligence Dashboard</div>',
    unsafe_allow_html=True,
)
head_left, head_year, head_right = st.columns([5, 1.2, 1], vertical_alignment="center")
with head_left:
    st.markdown(
        '<div class="dashboard-subtitle">📦 Phân tích hiệu suất giao hàng và tỷ lệ giao trễ</div>',
        unsafe_allow_html=True,
    )

try:
    years = load_years()
except Exception:
    logger.exception("Không đọc được danh sách năm từ gold.dim_date")
    st.error("Không thể kết nối dữ liệu. Hãy kiểm tra Postgres đã chạy và pipeline đã tạo bảng gold chưa.")
    st.stop()

with head_year:
    year_choice = st.selectbox("Năm", ["Tất cả"] + years, label_visibility="collapsed")
with head_right:
    if st.button("🔄 Làm mới", width="stretch"):
        load_years.clear()
        load_dashboard_data.clear()
        st.rerun()

selected_year = None if year_choice == "Tất cả" else int(year_choice)

try:
    data = load_dashboard_data(selected_year)
except Exception:
    logger.exception("Lỗi khi đọc dữ liệu dashboard")
    st.error("Không thể tải dữ liệu từ bảng gold. Hãy chạy lại pipeline.")
    st.stop()

kpis = data["kpis"].iloc[0]
total = int(kpis["total_orders"])
late_rate = "N/A" if pd.isna(kpis["late_rate"]) else f'{float(kpis["late_rate"]):.1f}%'
average = "N/A" if pd.isna(kpis["avg_delivery_days"]) else f'{float(kpis["avg_delivery_days"]):.1f} ngày'

# HÀNG 1: 4 THẺ KPI
for col, (label, value) in zip(
    st.columns(4, gap="medium"),
    [
        ("Tổng đơn hàng", f"{total:,}"),
        ("Tỷ lệ giao trễ", late_rate),
        ("Thời gian giao trung bình", average),
        ("Giá trị đơn đã giao", money(kpis["delivered_revenue"])),
    ],
):
    with col:
        kpi_card(label, value)

st.markdown('<div style="height: 15px"></div>', unsafe_allow_html=True)

# HÀNG 2: XU HƯỚNG THEO THÁNG + THEO BANG
col_trend, col_state = st.columns(2, gap="medium")

with col_trend:
    with panel("panel_trend", "Tỷ lệ giao trễ theo tháng", f"Chỉ hiển thị tháng có từ {MIN_ORDERS_PER_MONTH} đơn đủ dữ liệu đánh giá"):
        monthly = data["monthly"]
        if monthly.empty:
            st.info("Không đủ dữ liệu theo tháng cho bộ lọc này.")
        else:
            fig = px.line(
                monthly, x="month", y="late_rate", markers=True,
                labels={"month": "Tháng", "late_rate": "Tỷ lệ trễ (%)"},
                color_discrete_sequence=[RED],
            )
            fig.update_traces(hovertemplate="%{x|%m/%Y}: %{y:.1f}%<extra></extra>")
            st.plotly_chart(chart_layout(fig), theme=None, width="stretch", config={"displayModeBar": False})

with col_state:
    with panel("panel_state", "Top 10 bang có tỷ lệ trễ cao nhất", f"Chỉ tính bang có từ {MIN_ORDERS_PER_STATE} đơn đủ dữ liệu đánh giá"):
        state_df = data["state"]
        if state_df.empty:
            st.info("Không đủ dữ liệu theo bang cho bộ lọc này.")
        else:
            fig = px.bar(
                state_df.sort_values("late_rate"), x="late_rate", y="state", orientation="h",
                labels={"late_rate": "Tỷ lệ trễ (%)", "state": "Bang"},
                color_discrete_sequence=[RED],
            )
            fig.update_traces(hovertemplate="%{y}: %{x:.1f}%<extra></extra>")
            st.plotly_chart(chart_layout(fig), theme=None, width="stretch", config={"displayModeBar": False})

st.markdown('<div style="height: 10px"></div>', unsafe_allow_html=True)

# HÀNG 3: PHÂN BỔ SỐ NGÀY GIAO (toàn chiều rộng)
with panel("panel_days", "Phân bổ số ngày giao hàng", "Nhóm theo số ngày nguyên; đơn từ 60 ngày trở lên gộp vào cột 60"):
    days_df = data["days"]
    if days_df.empty:
        st.info("Chưa có dữ liệu số ngày giao hàng.")
    else:
        fig = px.bar(
            days_df, x="delivery_days", y="order_count",
            labels={"delivery_days": "Số ngày giao", "order_count": "Số đơn hàng"},
            color_discrete_sequence=[NAVY],
        )
        fig.update_traces(
            marker_line_width=0,
            customdata=[["60+" if day == 60 else str(day)] for day in days_df["delivery_days"]],
            hovertemplate="%{customdata[0]} ngày: %{y:,.0f} đơn<extra></extra>",
        )
        fig.update_xaxes(tickmode="array", tickvals=list(range(0, 61, 10)),
                         ticktext=["0", "10", "20", "30", "40", "50", "60+"])
        st.plotly_chart(chart_layout(fig), theme=None, width="stretch", config={"displayModeBar": False})

# HÀNG 4: TOP 10 TRỄ NHẤT (toàn chiều rộng)
with panel("panel_top_late", "Top 10 đơn giao trễ nhất", "Đơn đã giao trong lịch sử, sắp xếp theo số ngày vượt hạn dự kiến"):
    table_df = data["top_late"].rename(columns={
        "order_id": "Mã đơn hàng",
        "days_overdue": "Ngày vượt hạn",
        "delivery_days": "Ngày giao",
        "order_value": "Giá trị đơn",
    })
    if table_df.empty:
        st.info("Chưa có đơn hàng giao trễ.")
    else:
        table_df["Giá trị đơn"] = table_df["Giá trị đơn"].apply(money)
        st.dataframe(
            table_df, width="stretch", hide_index=True, height=420,
            column_config={
                "Mã đơn hàng": st.column_config.TextColumn("Mã đơn hàng", width=330),
                "Ngày vượt hạn": st.column_config.NumberColumn("Ngày vượt hạn", format="%d", width=140),
                "Ngày giao": st.column_config.NumberColumn("Ngày giao", format="%.1f", width=140),
                "Giá trị đơn": st.column_config.TextColumn("Giá trị đơn (BRL)", width=160),
            },
        )

st.caption(
    "Nguồn: PostgreSQL · gold.fact_orders (một dòng một đơn). "
    "SLA theo ngày lịch (giao đúng ngày dự kiến là đúng hạn). Tỷ lệ trễ chỉ tính trên đơn delivered có đủ ngày giao thực tế và dự kiến. Giá trị đơn = giá hàng + phí vận chuyển của đơn đã giao; không phải doanh thu kế toán. "
    f"Dữ liệu được cache {300 // 60} phút; bấm Làm mới để tải lại."
)


# Historical research results are not operational alerts.
st.subheader("Machine Learning — đánh giá lịch sử")
report = data.get("ml_report")
if not report:
    st.info("Chưa có lượt đánh giá ML chính thức. Chạy python -m src.ml.run sau khi Gold đã được cập nhật.")
else:
    st.caption("Kết quả toàn bộ tập test lịch sử, không áp dụng bộ lọc năm phía trên và không phải cảnh báo vận hành.")
    if not report["validation_research_gate"]:
        st.warning("Mô hình chưa đạt tiêu chí nghiên cứu trên Validation. Không công bố dự đoán từng đơn.")
    else:
        st.info("Ứng viên đạt tiêu chí nghiên cứu; chưa được phê duyệt vận hành.")
    st.write(f"Ứng viên: {report['selected']} | Run: {report['model_run_id']} | Test: {report['split_counts']['test']:,} đơn")
    versions = report.get("versions", {})
    if versions.get("xgboost"):
        st.caption(f"XGBoost {versions['xgboost']} · Thời gian chờ {report['wait_days']} ngày")
    rows = []
    for name, entry in {"baseline": report["baseline"], **report["models"]}.items():
        m = entry["test"]
        rows.append({"Mô hình": name, **{k: m[k] for k in ("accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc", "brier")}})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    st.caption("PR-AUC càng cao càng tốt; Brier càng thấp càng tốt. Ngưỡng và ứng viên được chọn trên Validation, không dùng Test để chọn.")
    matrix = report["models"][report["selected"]]["test"]["confusion_matrix"]
    st.dataframe(pd.DataFrame(matrix, index=["Thực tế đúng hạn", "Thực tế trễ"], columns=["Dự đoán đúng hạn", "Dự đoán trễ"]), width="stretch")
    if report["validation_research_gate"] and not data["evaluation"].empty:
        evaluation = data["evaluation"]
        evaluation = evaluation[evaluation.model_run_id == report["model_run_id"]]
        st.caption("Dự đoán lịch sử theo bộ lọc năm (tối đa 100 dòng).")
        st.dataframe(evaluation.head(100), hide_index=True, width="stretch")
