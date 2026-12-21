import numpy as np
import pandas as pd
import pytest
from src.ml.features import FEATURES, EXTENDED, ROUTE, BASE, unique
from src.ml.evaluate import WAIT_DAYS, matrix, splits, metrics


def test_feature_allowlist():
    assert [len(set(x)) for x in (BASE, FEATURES, EXTENDED, ROUTE)] == [4, 16, 24, 28]
    assert not {
        "is_late",
        "order_delivered_customer_date",
        "order_status",
        "delivery_days",
        "review_score",
        "days_overdue",
        "order_id",
    } & set(ROUTE)


def test_duplicate_conflict():
    with pytest.raises(ValueError, match="conflicting"):
        unique(pd.DataFrame({"id": ["x", "x"], "value": [1, 2]}), ["id"])
    assert len(unique(pd.DataFrame({"id": ["x", "x"], "value": [1, 1]}), ["id"])) == 1


def timeline(freq):
    purchases = pd.date_range("2017-01-01", periods=1200, freq=freq)
    return pd.DataFrame(
        {
            "order_id": list(map(str, range(len(purchases)))),
            "order_purchase_timestamp": purchases,
            "order_delivered_customer_date": purchases + pd.Timedelta(hours=20),
            "is_late": np.arange(len(purchases)) % 2,
        }
    )


def test_temporal_label_availability():
    # Daily orders give every training window room for the 45-day gap.
    f = timeline("D")
    f.loc[0, "order_delivered_customer_date"] = f.order_purchase_timestamp.iloc[480]
    parts, cuts = splits(f.sample(frac=1, random_state=7))
    assert WAIT_DAYS == 45
    assert [len(p) for p in parts] == [434, 195, 195, 240]
    assert "0" not in set(parts[0].order_id)
    for part, cut in zip(parts[:3], cuts):
        assert part.order_delivered_customer_date.max() < pd.Timestamp(cut)
        assert part.order_purchase_timestamp.max() < pd.Timestamp(cut) - pd.Timedelta(days=WAIT_DAYS)
    assert parts[-1].order_purchase_timestamp.min() == pd.Timestamp(cuts[-1])
    assert len(set.union(*(set(part.order_id) for part in parts))) == sum(map(len, parts))


def test_short_window_rejected():
    with pytest.raises(ValueError, match="45-day waiting period"):
        splits(timeline("h"))


def test_model_rejects_future_delivery():
    with pytest.raises(ValueError, match="purchase-time"):
        matrix(timeline("D"), ["order_delivered_customer_date"])


def test_metrics_confusion():
    m = metrics([0, 0, 1, 1], np.array([0.1, 0.7, 0.2, 0.9]), 0.5)
    assert m["confusion_matrix"] == [[1, 1], [1, 1]]
    assert m["precision"] == m["recall"] == 0.5


def test_record_runtime_can_identify_cpu_build():
    from src.ml.run import runtime_versions

    versions = runtime_versions()
    assert all(versions[k] for k in ("python", "xgboost", "scikit-learn", "pandas", "numpy", "joblib"))
