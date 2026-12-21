"""Read all supplied CSVs and compute an independent pandas reference for Local Gold.

This is a source audit, not execution of the PostgreSQL SQL or Databricks job.
"""
import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from src.pipelines.load_bronze import CSV_COLUMNS, csv_frames, source_paths
from src.pipelines.validate_gold import MAX_ANOMALY_RATE
from src.utils.db_utils import PROJECT_ROOT


def delivery_metrics(orders):
    dates = ['order_purchase_timestamp', 'order_delivered_customer_date', 'order_estimated_delivery_date']
    purchase, actual, estimated = [pd.to_datetime(orders[k], errors='raise') for k in dates]
    delivered = orders.order_status.eq('delivered')
    eligible = delivered & actual.notna() & estimated.notna()
    delta = (actual.dt.normalize() - estimated.dt.normalize()).dt.days
    return pd.DataFrame({
        'delivery_days': (actual - purchase).dt.total_seconds() / 86400,
        'is_late': delta.gt(0).astype('boolean').where(eligible),
        'days_overdue': delta.clip(lower=0).where(eligible),
    }, index=orders.index)


def audit(raw_dir):
    paths = source_paths(raw_dir)
    sources = {}
    for name, path in paths.items():
        n = sum(len(frame) for frame in csv_frames(path, CSV_COLUMNS[name]))
        if not n:
            raise ValueError(f'Empty CSV: {path}')
        with path.open('rb') as f:
            digest = hashlib.file_digest(f, 'sha256').hexdigest() if hasattr(hashlib, 'file_digest') else hashlib.sha256(f.read()).hexdigest()
        sources[name] = {'rows': n, 'sha256': digest}
    def read(name):
        return pd.read_csv(paths[name], dtype=str, keep_default_na=False).replace('', None)
    o, i, c = [read(k) for k in ('orders', 'order_items', 'customers')]
    p, s, pay = [read(k) for k in ('products', 'sellers', 'order_payments')]
    for frame, keys in [(o, ['order_id', 'customer_id']), (i, ['order_id', 'order_item_id', 'product_id', 'seller_id']), (c, ['customer_id']), (p, ['product_id']), (s, ['seller_id']), (pay, ['order_id', 'payment_sequential'])]:
        for key in keys:
            frame[key] = frame[key].str.strip().replace('', None)
    i['order_item_id'] = pd.to_numeric(i.order_item_id, errors='raise').astype('Int64')
    pay['payment_sequential'] = pd.to_numeric(pay.payment_sequential, errors='raise').astype('Int64')
    i[['price', 'freight_value']] = i[['price', 'freight_value']].apply(pd.to_numeric, errors='raise')
    o['order_status'] = o.order_status.str.strip().str.lower()
    for col in ['order_purchase_timestamp', 'order_approved_at', 'order_delivered_carrier_date', 'order_delivered_customer_date', 'order_estimated_delivery_date']:
        o[col] = pd.to_datetime(o[col], errors='raise')
    pd.to_datetime(i.shipping_limit_date, errors='raise')
    checks = {}
    for label, frame, keys in [('orders', o, ['order_id']), ('items', i, ['order_id', 'order_item_id']), ('customers', c, ['customer_id']), ('products', p, ['product_id']), ('sellers', s, ['seller_id']), ('payments', pay, ['order_id', 'payment_sequential'])]:
        checks[label + '_null_key'] = int(frame[keys].isna().any(axis=1).sum())
        checks[label + '_duplicate_key'] = int(frame.duplicated(keys).sum())
    for label, child, child_key, parent, parent_key in [('order_customer', o, 'customer_id', c, 'customer_id'), ('item_order', i, 'order_id', o, 'order_id'), ('item_product', i, 'product_id', p, 'product_id'), ('item_seller', i, 'seller_id', s, 'seller_id'), ('payment_order', pay, 'order_id', o, 'order_id')]:
        checks[label + '_orphan'] = int((child[child_key].isna() | ~child[child_key].isin(parent[parent_key])).sum())
    checks['missing_purchase_date'] = int(o.order_purchase_timestamp.isna().sum())
    checks['invalid_item_money'] = int((i[['price', 'freight_value']].isna() | i[['price', 'freight_value']].lt(0)).any(axis=1).sum())
    m = delivery_metrics(o)
    checks['negative_delivery_days'] = int(m.delivery_days.lt(0).sum())
    delivered = o.order_status.eq('delivered')
    actual, estimated = o.order_delivered_customer_date, o.order_estimated_delivery_date
    warnings = {'delivered_missing_date': int((delivered & (actual.isna() | estimated.isna())).sum()), 'non_delivered_with_actual_date': int((~delivered & actual.notna()).sum())}
    grouped = i.groupby('order_id').agg(item_count=('order_item_id', 'size'), items_value=('price', 'sum'), freight_value=('freight_value', 'sum'))
    fact = o.join(m).merge(grouped, left_on='order_id', right_index=True, how='left', validate='one_to_one')
    checks['fact_row_count_difference'] = abs(len(fact) - len(o))
    checks['fact_item_count_difference'] = abs(int(fact.item_count.fillna(0).sum()) - len(i))
    eligible = int(m.is_late.notna().sum())
    late = int(m.is_late.sum())
    limit = int(len(o) * MAX_ANOMALY_RATE)
    return {'scope': 'Independent pandas reference; no PostgreSQL or Databricks execution', 'sources': sources,
            'total_source_rows': sum(v['rows'] for v in sources.values()), 'source_checks': checks,
            'source_anomalies': warnings, 'anomaly_limit_per_rule': limit,
            'source_check_status': 'PASS' if not any(checks.values()) and max(warnings.values()) <= limit else 'FAIL',
            'reference': {'fact_orders': len(fact), 'dim_customer': len(c), 'dim_date': int((o.order_purchase_timestamp.max().normalize() - o.order_purchase_timestamp.min().normalize()).days + 1),
                          'orders_delivered': int(delivered.sum()), 'evaluable_orders': eligible, 'late_orders': late, 'on_time_orders': eligible-late,
                          'late_rate_pct': 100 * late / eligible if eligible else None,
                          'timestamp_false_late': int((m.is_late.eq(False).fillna(False) & actual.gt(estimated)).sum()),
                          'avg_delivered_days': float(m.delivery_days[delivered].mean()),
                          'delivered_order_value_brl': round(float((fact.items_value + fact.freight_value.fillna(0))[fact.order_status.eq('delivered')].sum()), 2),
                          'purchase_min': str(o.order_purchase_timestamp.min()), 'purchase_max': str(o.order_purchase_timestamp.max())}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--raw-dir', type=Path, default=PROJECT_ROOT / 'data/raw')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = audit(args.raw_dir)
    report = json.dumps(result, indent=2, ensure_ascii=False)
    print(report)
    if args.output:
        args.output.write_text(report + '\n', encoding='utf-8')
    return int(result['source_check_status'] != 'PASS')


if __name__ == '__main__':
    raise SystemExit(main())
