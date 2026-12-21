import pandas as pd
from src.pipelines.audit_source import delivery_metrics


def test_reference_calendar_sla_and_unknown():
    o = pd.DataFrame({
        'order_status': ['delivered', 'delivered', 'shipped', 'delivered'],
        'order_purchase_timestamp': ['2018-01-01 00:00:00'] * 4,
        'order_delivered_customer_date': ['2018-01-03 14:00:00', '2018-01-04 14:00:00', '2018-01-03 14:00:00', None],
        'order_estimated_delivery_date': ['2018-01-03 00:00:00'] * 4,
    })
    m = delivery_metrics(o)
    assert m.is_late.iloc[:2].tolist() == [False, True]
    assert m.is_late.iloc[2:].isna().all()
    assert m.days_overdue.iloc[:2].tolist() == [0, 1]
    assert m.days_overdue.iloc[2:].isna().all()
