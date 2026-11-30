import io
import pandas as pd
import plotly.express as px
import streamlit as st

st.set_page_config(
    page_title="产品名称分类订单数据看板",
    page_icon="📦",
    layout="wide",
)

EXPECTED_COLUMNS = [
    "Line Status",
    "PO Number",
    "Order Date",
    "Merchant SKU",
    "Vendor SKU",
    "OMS ID",
    "产品名称",
    "品牌",
    "产品SKU",
    "产品属性",
    "运营",
    "Description",
    "Unit Cost",
    "Unit Cost Currency",
    "Quantity",
    "Total Cost",
    "ShipTo Name",
    "Customer Order Number",
    "ShipTo Address1",
    "ShipTo Address2",
    "ShipTo City",
    "ShipTo State",
    "ShipTo Country",
    "ShipTo Postal Code",
    "ShipTo Day Phone",
]

NUMERIC_COLS = ["Unit Cost", "Quantity", "Total Cost"]
TEXT_COLS = [
    "Line Status",
    "PO Number",
    "Merchant SKU",
    "Vendor SKU",
    "OMS ID",
    "产品名称",
    "品牌",
    "产品SKU",
    "产品属性",
    "运营",
    "Description",
    "Unit Cost Currency",
    "ShipTo City",
    "ShipTo State",
    "ShipTo Country",
]


def clean_currency_series(series: pd.Series) -> pd.Series:
    cleaned = (
        series.astype(str)
        .str.replace(r"[^0-9.-]", "", regex=True)
        .replace({"": None, "nan": None, "None": None})
    )
    return pd.to_numeric(cleaned, errors="coerce").fillna(0.0)


@st.cache_data(show_spinner="正在解析与清洗数据...")
def load_and_clean_data(file_bytes: bytes, filename: str) -> pd.DataFrame:
    lower_name = filename.lower()
    buffer = io.BytesIO(file_bytes)

    if lower_name.endswith(".csv"):
        try:
            df = pd.read_csv(buffer, dtype=str)
        except UnicodeDecodeError:
            buffer.seek(0)
            df = pd.read_csv(buffer, dtype=str, encoding="gb18030")
    elif lower_name.endswith((".xlsx", ".xls")):
        df = pd.read_excel(buffer, dtype=str)
    else:
        raise ValueError("仅支持上传 .csv、.xlsx 或 .xls 文件")

    df.columns = [str(c).strip() for c in df.columns]

    # 补齐缺失列，避免字段变动导致报错
    for col in EXPECTED_COLUMNS:
        if col not in df.columns:
            df[col] = ""

    for col in TEXT_COLS:
        df[col] = df[col].fillna("").astype(str).str.strip()

    df["产品名称"] = df["产品名称"].replace("", "未命名产品")
    df["品牌"] = df["品牌"].replace("", "未标注品牌")
    df["运营"] = df["运营"].replace("", "未分配运营")
    df["Line Status"] = df["Line Status"].replace("", "未知状态")

    for num_col in NUMERIC_COLS:
        df[num_col] = clean_currency_series(df[num_col])

    # 若 Total Cost 为 0 或缺失，按 Unit Cost * Quantity 自动回填
    missing_total_mask = (df["Total Cost"] == 0) & (
        (df["Unit Cost"] != 0) & (df["Quantity"] != 0)
    )
    df.loc[missing_total_mask, "Total Cost"] = (
        df.loc[missing_total_mask, "Unit Cost"] * df.loc[missing_total_mask, "Quantity"]
    )

    df["Order Date"] = pd.to_datetime(df["Order Date"], errors="coerce")
    return df


def format_currency(val: float, currency: str = "$") -> str:
    return f"{currency}{val:,.2f}"


st.title("📦 按「产品名称」分类的数据看板")
st.caption("支持上传 CSV / Excel 订单明细，按「产品名称」聚合销量、总成本、均价与订单分布。")

with st.sidebar:
    st.header("1. 数据上传")
    uploaded_file = st.file_uploader(
        "上传订单数据表（CSV / XLSX / XLS）",
        type=["csv", "xlsx", "xls"],
    )
    top_n = st.slider("图表展示 Top N 产品名称", min_value=5, max_value=30, value=15, step=1)

if uploaded_file is None:
    st.info("请先在左侧边栏上传包含上述表头的 CSV 或 Excel 文件。")
    with st.expander("查看期望的标准表头（共 25 列）"):
        st.code("\t".join(EXPECTED_COLUMNS), language="text")
    st.stop()

try:
    raw_df = load_and_clean_data(uploaded_file.getvalue(), uploaded_file.name)
except Exception as exc:
    st.error(f"文件读取失败：{exc}")
    st.stop()

if raw_df.empty:
    st.warning("上传的文件中没有有效数据行。")
    st.stop()

# 侧边栏筛选器
with st.sidebar:
    st.header("2. 多维筛选")

    valid_dates = raw_df["Order Date"].dropna()
    if not valid_dates.empty:
        min_date = valid_dates.min().date()
        max_date = valid_dates.max().date()
        date_range = st.date_input(
            "Order Date 范围",
            value=(min_date, max_date),
            min_value=min_date,
            max_value=max_date,
        )
    else:
        date_range = None

    brands = sorted(raw_df["品牌"].unique().tolist())
    selected_brands = st.multiselect("品牌", options=brands, default=brands)

    ops = sorted(raw_df["运营"].unique().tolist())
    selected_ops = st.multiselect("运营", options=ops, default=ops)

    statuses = sorted(raw_df["Line Status"].unique().tolist())
    selected_statuses = st.multiselect("Line Status", options=statuses, default=statuses)

    name_keyword = st.text_input("产品名称关键词搜索", placeholder="输入关键词模糊筛选...")

# 应用筛选条件
df = raw_df.copy()

if date_range and len(date_range) == 2:
    start_dt = pd.to_datetime(date_range[0])
    end_dt = pd.to_datetime(date_range[1]) + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)
    df = df[df["Order Date"].isna() | ((df["Order Date"] >= start_dt) & (df["Order Date"] <= end_dt))]

if selected_brands:
    df = df[df["品牌"].isin(selected_brands)]
if selected_ops:
    df = df[df["运营"].isin(selected_ops)]
if selected_statuses:
    df = df[df["Line Status"].isin(selected_statuses)]
if name_keyword.strip():
    kw = name_keyword.strip().lower()
    df = df[df["产品名称"].str.lower().str.contains(kw, na=False)]

if df.empty:
    st.warning("当前筛选条件下没有匹配的数据，请调整左侧筛选条件。")
    st.stop()

# 币种符号识别（默认 $）
currencies = [c for c in df["Unit Cost Currency"].unique() if c]
currency_prefix = currencies[0] if len(currencies) == 1 else "$"

# 顶部核心 KPI
total_cost = float(df["Total Cost"].sum())
total_qty = float(df["Quantity"].sum())
line_count = len(df)
unique_po = df["PO Number"].replace("", pd.NA).dropna().nunique()
unique_products = df["产品名称"].nunique()
avg_unit_price = (total_cost / total_qty) if total_qty > 0 else 0.0

k1, k2, k3, k4, k5 = st.columns(5)
k1.metric("产品名称分类数", f"{unique_products:,}")
k2.metric("总销量 (Quantity)", f"{total_qty:,.0f}")
k3.metric("总金额 (Total Cost)", format_currency(total_cost, currency_prefix))
k4.metric("加权单价 (Total / Qty)", format_currency(avg_unit_price, currency_prefix))
k5.metric("订单行数 / PO 数", f"{line_count:,} / {unique_po:,}")

st.divider()

# 按「产品名称」分类汇总
grouped = (
    df.groupby("产品名称", as_index=False)
    .agg(
        订单行数=("PO Number", "count"),
        独立PO数=("PO Number", lambda s: s[s != ""].nunique()),
        总销量=("Quantity", "sum"),
        总金额=("Total Cost", "sum"),
        涉及品牌=("品牌", lambda s: " / ".join(sorted(set(x for x in s if x)))),
        涉及运营=("运营", lambda s: " / ".join(sorted(set(x for x in s if x)))),
        产品SKU数=("产品SKU", lambda s: s[s != ""].nunique()),
        MerchantSKU数=("Merchant SKU", lambda s: s[s != ""].nunique()),
    )
)

grouped["加权均价"] = grouped.apply(
    lambda r: (r["总金额"] / r["总销量"]) if r["总销量"] > 0 else 0.0, axis=1
)
grouped["金额占比(%)"] = (
    (grouped["总金额"] / total_cost * 100) if total_cost > 0 else 0.0
)
grouped["销量占比(%)"] = (
    (grouped["总销量"] / total_qty * 100) if total_qty > 0 else 0.0
)

sort_metric = st.selectbox(
    "分类汇总排序依据",
    options=["总金额", "总销量", "订单行数", "加权均价"],
    index=0,
)
grouped = grouped.sort_values(by=sort_metric, ascending=False).reset_index(drop=True)

# 图表区：按产品名称排行
chart_df = grouped.head(top_n).sort_values(by=sort_metric, ascending=True)
col_left, col_right = st.columns([1.3, 1])

with col_left:
    st.subheader(f"Top {min(top_n, len(grouped))} 产品名称 - {sort_metric}")
    fig_bar = px.bar(
        chart_df,
        x=sort_metric,
        y="产品名称",
        orientation="h",
        text=sort_metric,
        hover_data=["总销量", "总金额", "订单行数", "涉及品牌", "涉及运营"],
    )
    fig_bar.update_traces(texttemplate="%{text:,.2f}", textposition="outside")
    fig_bar.update_layout(
        height=max(380, min(top_n, len(grouped)) * 32),
        margin=dict(l=10, r=20, t=20, b=20),
        yaxis_title="",
    )
    st.plotly_chart(fig_bar, use_container_width=True)

with col_right:
    st.subheader("产品名称金额分布（含其他）")
    if len(grouped) > top_n:
        head_pie = grouped.head(top_n)[["产品名称", "总金额"]].copy()
        other_sum = grouped.iloc[top_n:]["总金额"].sum()
        pie_df = pd.concat(
            [head_pie, pd.DataFrame([{"产品名称": "其他产品", "总金额": other_sum}])],
            ignore_index=True,
        )
    else:
        pie_df = grouped[["产品名称", "总金额"]].copy()

    fig_pie = px.pie(
        pie_df,
        names="产品名称",
        values="总金额",
        hole=0.45,
    )
    fig_pie.update_traces(textposition="inside", textinfo="percent+label")
    fig_pie.update_layout(
        height=420,
        showlegend=False,
        margin=dict(l=10, r=10, t=20, b=20),
    )
    st.plotly_chart(fig_pie, use_container_width=True)

st.divider()

# 产品名称分类汇总表
st.subheader("📋 按「产品名称」分类汇总明细")
display_summary = grouped.copy()
display_summary["总销量"] = display_summary["总销量"].map(lambda x: f"{x:,.0f}")
display_summary["总金额"] = display_summary["总金额"].map(lambda x: format_currency(x, currency_prefix))
display_summary["加权均价"] = display_summary["加权均价"].map(lambda x: format_currency(x, currency_prefix))
display_summary["金额占比(%)"] = display_summary["金额占比(%)"].map(lambda x: f"{x:.2f}%")
display_summary["销量占比(%)"] = display_summary["销量占比(%)"].map(lambda x: f"{x:.2f}%")

st.dataframe(display_summary, use_container_width=True, hide_index=True)

csv_summary = grouped.to_csv(index=False).encode("utf-8-sig")
st.download_button(
    label="⬇️ 下载「产品名称」分类汇总 CSV",
    data=csv_summary,
    file_name="产品名称分类汇总.csv",
    mime="text/csv",
)

# 单个产品名称下钻查看原始订单行
st.divider()
st.subheader("🔍 单个「产品名称」原始订单下钻")
selected_product = st.selectbox(
    "选择产品名称查看对应订单明细",
    options=grouped["产品名称"].tolist(),
)

detail_df = df[df["产品名称"] == selected_product].copy()
if "Order Date" in detail_df.columns:
    detail_df["Order Date"] = detail_df["Order Date"].dt.strftime("%Y-%m-%d %H:%M:%S").fillna("")

st.write(
    f"**{selected_product}** 共匹配 **{len(detail_df)}** 条订单行，"
    f"总销量 **{detail_df['Quantity'].sum():,.0f}**，总金额 **{format_currency(detail_df['Total Cost'].sum(), currency_prefix)}**。"
)
st.dataframe(detail_df, use_container_width=True, hide_index=True)
