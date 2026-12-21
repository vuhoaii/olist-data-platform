"""One row per order; historical snapshot, not point-in-time operational proof."""

import numpy as np
import pandas as pd

NUM = [
    "purchase_hour",
    "purchase_dayofweek",
    "purchase_month",
    "estimated_delivery_days",
    "item_count",
    "distinct_product_count",
    "distinct_seller_count",
    "items_value",
    "freight_value",
    "avg_item_price",
    "freight_ratio",
    "avg_seller_customer_distance_km",
    "max_seller_customer_distance_km",
]
CAT = ["customer_state", "primary_seller_state", "top_product_category"]
FEATURES = NUM + CAT
BASE = NUM[:4]
EXTRA_NUM = [
    "promised_weekdays",
    "route_km_per_day",
    "same_state",
    "freight_per_km",
    "order_volume_7d",
    "state_volume_ratio",
]
EXTRA_CAT = ["customer_region", "seller_region"]
EXTENDED = FEATURES + EXTRA_NUM + EXTRA_CAT
ROUTE_NUM = ["region_days_margin", "state_days_margin", "seller_days_margin", "route_days_margin"]
ROUTE = EXTENDED + ROUTE_NUM
COLS = {
    "orders": [
        "order_id",
        "customer_id",
        "order_status",
        "order_purchase_timestamp",
        "order_estimated_delivery_date",
        "order_delivered_customer_date",
    ],
    "order_items": ["order_id", "order_item_id", "product_id", "seller_id", "price", "freight_value"],
    "customers": ["customer_id", "customer_state", "customer_zip_code_prefix"],
    "sellers": ["seller_id", "seller_state", "seller_zip_code_prefix"],
    "products": ["product_id", "product_category_name"],
    "geolocation": ["geolocation_zip_code_prefix", "geolocation_lat", "geolocation_lng"],
}


def unique(df, keys):
    df = df.drop_duplicates()
    if df[keys].isna().any().any() or df.duplicated(keys).any():
        raise ValueError(f"Missing or conflicting key: {keys}")
    return df.copy()


def mode(df, col, name):
    counts = df.dropna(subset=[col]).groupby(["order_id", col]).size().rename("n").reset_index()
    return (
        counts.sort_values(["order_id", "n", col], ascending=[True, False, True])
        .drop_duplicates("order_id")[["order_id", col]]
        .rename(columns={col: name})
    )


def volume_features(orders):
    """At each purchase use earlier calendar days only, across all order statuses."""
    days = orders.order_purchase_timestamp.dt.normalize()
    state = orders.customer_state.fillna("unknown")
    counts = pd.crosstab(days, state)
    calendar = pd.date_range(days.min(), days.max())
    counts = counts.reindex(calendar, fill_value=0).shift(1)
    week = counts.rolling(7, min_periods=7).sum()
    previous = counts.shift(7).rolling(28, min_periods=28).sum()
    # Four times a weekly count compared with the previous four weeks.
    ratio = ((week * 4 + 4) / (previous + 4)).stack().rename("state_volume_ratio")
    keys = pd.MultiIndex.from_arrays([days, state])
    orders["state_volume_ratio"] = ratio.reindex(keys).to_numpy()
    orders["order_volume_7d"] = days.map(week.sum(axis=1, min_count=1))


def promise_history(orders):
    """Compare the promise with earlier quotes. Use no statuses or actual delivery dates."""
    day = orders.order_purchase_timestamp.dt.normalize()
    for name, group in [
        ("region", orders.customer_region),
        ("state", orders.customer_state),
        ("seller", orders.primary_seller_id),
        ("route", orders.primary_seller_state + "_" + orders.customer_state),
    ]:
        history = pd.DataFrame(
            {"day": day, "group": group.fillna("unknown"), "days": orders.estimated_delivery_days}
        )
        daily = history.groupby(["group", "day"], sort=True).days.agg(["sum", "count"])
        # All purchases on the same day use the same previous-day reference.
        past = daily.groupby(level=0).cumsum() - daily
        expected = past["sum"].div(past["count"].where(past["count"] >= 10))
        keys = pd.MultiIndex.from_frame(history[["group", "day"]])
        orders[name + "_days_margin"] = (
            orders.estimated_delivery_days - expected.reindex(keys).to_numpy()
        )


def build_features(sources):
    s = {k: sources[k][v].copy() for k, v in COLS.items()}
    for df in s.values():
        for c in df:
            df[c] = df[c].astype("string").str.strip().replace("", pd.NA)
    o = unique(s["orders"], ["order_id"])
    it = s["order_items"]
    for c in ["order_item_id", "price", "freight_value"]:
        it[c] = pd.to_numeric(it[c], errors="raise")
    it = unique(it, ["order_id", "order_item_id"])
    if (
        it[["price", "freight_value"]].isna().any().any()
        or (it[["price", "freight_value"]] < 0).any().any()
    ):
        raise ValueError("Invalid item amounts")
    cu = unique(s["customers"], ["customer_id"])
    se = unique(s["sellers"], ["seller_id"])
    pr = unique(s["products"], ["product_id"])
    geo = s["geolocation"].drop_duplicates().copy()
    for c in ["geolocation_lat", "geolocation_lng"]:
        geo[c] = pd.to_numeric(geo[c], errors="coerce")
    geo = geo[geo.geolocation_lat.between(-90, 90) & geo.geolocation_lng.between(-180, 180)].copy()
    geo["zip"] = geo.geolocation_zip_code_prefix.str.zfill(5)
    geo = geo.groupby("zip")[["geolocation_lat", "geolocation_lng"]].mean().reset_index()
    for df, prefix in [(cu, "customer"), (se, "seller")]:
        df[prefix + "_state"] = df[prefix + "_state"].str.upper()
        df["zip"] = df[prefix + "_zip_code_prefix"].str.zfill(5)
    cu = cu.merge(geo, on="zip", how="left", validate="many_to_one").rename(
        columns={"geolocation_lat": "clat", "geolocation_lng": "clng"}
    )
    se = se.merge(geo, on="zip", how="left", validate="many_to_one").rename(
        columns={"geolocation_lat": "slat", "geolocation_lng": "slng"}
    )
    cu["customer_region"] = cu["zip"].str[:2]
    se["seller_region"] = se["zip"].str[:2]
    o = o.merge(
        cu[["customer_id", "customer_state", "clat", "clng", "customer_region"]],
        on="customer_id",
        how="left",
        validate="many_to_one",
    )
    it = (
        it.merge(pr, on="product_id", how="left", validate="many_to_one")
        .merge(
            se[["seller_id", "seller_state", "slat", "slng", "seller_region"]],
            on="seller_id",
            how="left",
            validate="many_to_one",
        )
        .merge(o[["order_id", "clat", "clng"]], on="order_id", how="left", validate="many_to_one")
    )
    it["product_category_name"] = it.product_category_name.fillna("unknown")
    lat1, lat2, dlon = [np.radians(it[c].astype(float)) for c in ["clat", "slat", "slng"]]
    dlon = dlon - np.radians(it.clng.astype(float))
    a = np.sin((lat2 - lat1) / 2) ** 2 + np.cos(lat1) * np.cos(lat2) * np.sin(dlon / 2) ** 2
    it["distance"] = 12742 * np.arcsin(np.sqrt(a.clip(0, 1)))
    agg = (
        it.groupby("order_id")
        .agg(
            item_count=("order_item_id", "size"),
            distinct_product_count=("product_id", "nunique"),
            distinct_seller_count=("seller_id", "nunique"),
            items_value=("price", "sum"),
            freight_value=("freight_value", "sum"),
            avg_item_price=("price", "mean"),
            avg_seller_customer_distance_km=("distance", "mean"),
            max_seller_customer_distance_km=("distance", "max"),
        )
        .reset_index()
    )
    agg["freight_ratio"] = agg.freight_value / agg.items_value.where(agg.items_value > 0)
    for table in [
        agg,
        mode(it, "seller_id", "primary_seller_id"),
        mode(it, "seller_region", "seller_region"),
        mode(it, "seller_state", "primary_seller_state"),
        mode(it, "product_category_name", "top_product_category"),
    ]:
        o = o.merge(table, on="order_id", how="left", validate="one_to_one")
    for c in [
        "order_purchase_timestamp",
        "order_estimated_delivery_date",
        "order_delivered_customer_date",
    ]:
        o[c] = pd.to_datetime(o[c], errors="coerce")
    p, e, d = [
        o[c]
        for c in [
            "order_purchase_timestamp",
            "order_estimated_delivery_date",
            "order_delivered_customer_date",
        ]
    ]
    o["purchase_hour"] = p.dt.hour
    o["purchase_dayofweek"] = (p.dt.dayofweek + 1) % 7 + 1
    o["purchase_month"] = p.dt.month
    o["estimated_delivery_days"] = (e.dt.normalize() - p.dt.normalize()).dt.days
    volume_features(o)
    promise_history(o)
    o["same_state"] = o.customer_state.eq(o.primary_seller_state).astype("Float64")
    o["route_km_per_day"] = o.max_seller_customer_distance_km / o.estimated_delivery_days.clip(lower=1)
    o["freight_per_km"] = o.freight_value / o.avg_seller_customer_distance_km.clip(lower=1)
    has_dates = p.notna() & e.notna()
    o["promised_weekdays"] = np.nan
    # Weekdays after the purchase up to and including the promised date.
    o.loc[has_dates, "promised_weekdays"] = np.busday_count(
        p[has_dates].to_numpy(dtype="datetime64[D]") + 1,
        e[has_dates].to_numpy(dtype="datetime64[D]") + 1,
    )
    valid = (
        o.order_status.str.lower().eq("delivered")
        & p.notna()
        & e.notna()
        & d.notna()
        & (d >= p)
        & (e.dt.normalize() >= p.dt.normalize())
    )
    o["is_late"] = (d.dt.normalize() > e.dt.normalize()).astype(int)
    metadata = ["order_id", "order_purchase_timestamp", "order_delivered_customer_date", "is_late"]
    return o.loc[valid, metadata + ROUTE].copy()
