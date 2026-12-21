"""Chronological evaluation of historical delivery risk. Test is for reporting only."""

import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.impute import SimpleImputer
from sklearn.preprocessing import OneHotEncoder
from sklearn.pipeline import Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    precision_score,
    recall_score,
    f1_score,
    roc_auc_score,
    average_precision_score,
    brier_score_loss,
    confusion_matrix,
    precision_recall_curve,
)
from xgboost import XGBClassifier
from .features import BASE, NUM, CAT, FEATURES, EXTRA_NUM, EXTRA_CAT, EXTENDED, ROUTE_NUM, ROUTE

WAIT_DAYS = 45
CUTS = (0.40, 0.60, 0.80)
NAMES = ("train", "calibration", "validation", "test")
NUMERIC = NUM + EXTRA_NUM + ROUTE_NUM
CATEGORICAL = CAT + EXTRA_CAT


def _partition(frame):
    f = frame.sort_values(["order_purchase_timestamp", "order_id"]).copy()
    if f.order_id.isna().any() or f.order_id.duplicated().any() or len(f) < 1000:
        raise ValueError("Expected at least 1000 unique orders")
    p, d = f.order_purchase_timestamp, f.order_delivered_customer_date
    if p.isna().any() or d.isna().any() or (d < p).any() or not f.is_late.isin([0, 1]).all():
        raise ValueError("Invalid timestamps or labels in the historical cohort")
    cuts = [p.iloc[int(len(f) * q)] for q in CUTS]
    parts, audit = [], {}
    start = p.min()
    # Exclude recent purchases uniformly first, then exclude unresolved deliveries.
    # The final test period retains all outcomes and starts at the old 80% cut.
    for name, stop in zip(NAMES[:3], cuts):
        period = (p >= start) & (p < stop)
        mature = period & (p < stop - pd.Timedelta(days=WAIT_DAYS))
        known = mature & (d < stop)
        audit[name] = dict(
            window=int(period.sum()),
            wait_excluded=int((period & ~mature).sum()),
            unresolved=int((mature & ~known).sum()),
            kept=int(known.sum()),
        )
        parts.append(f.loc[known])
        start = stop
    parts.append(f.loc[p >= cuts[-1]])
    for name, part in zip(NAMES, parts):
        if part.is_late.nunique() != 2:
            raise ValueError(f"{name} needs both classes after the {WAIT_DAYS}-day waiting period")
    return parts, [str(t) for t in cuts], audit


def splits(frame):
    parts, cuts, _ = _partition(frame)
    return parts, cuts


def matrix(f, cols):
    if not set(cols).issubset(set(NUMERIC + CATEGORICAL)):
        raise ValueError("Only purchase-time features are allowed")
    x = f[cols].copy()
    for c in cols:
        x[c] = (
            pd.to_numeric(x[c], errors="coerce").astype(float)
            if c in NUMERIC
            else x[c].fillna("unknown").astype(str)
        )
    return x


def metrics(y, p, t):
    pred = (p >= t).astype(int)
    return {
        "accuracy": float(accuracy_score(y, pred)),
        "precision": float(precision_score(y, pred, zero_division=0)),
        "recall": float(recall_score(y, pred, zero_division=0)),
        "f1": float(f1_score(y, pred, zero_division=0)),
        "roc_auc": float(roc_auc_score(y, p)),
        "pr_auc": float(average_precision_score(y, p)),
        "brier": float(brier_score_loss(y, p)),
        "confusion_matrix": confusion_matrix(y, pred, labels=[0, 1]).tolist(),
    }


def logit(p):
    p = np.clip(np.asarray(p, dtype=float), 1e-6, 1 - 1e-6)
    return np.log(p / (1 - p)).reshape(-1, 1)


def probability(c, x):
    return c["calibrator"].predict_proba(logit(c["model"].predict_proba(x)[:, 1]))[:, 1]


def _fit(train, cal, val, cols, params):
    y = train.is_late.astype(int)
    steps = [("num", SimpleImputer(strategy="median"), [c for c in cols if c in NUMERIC])]
    if any(c in CATEGORICAL for c in cols):
        steps.append(
            ("cat", OneHotEncoder(handle_unknown="ignore"), [c for c in cols if c in CATEGORICAL])
        )
    settings = dict(
        n_estimators=350,
        max_depth=4,
        learning_rate=0.03,
        min_child_weight=5,
        subsample=0.85,
        colsample_bytree=0.85,
        reg_lambda=5,
        scale_pos_weight=float((y == 0).sum() / (y == 1).sum()),
        eval_metric="aucpr",
        tree_method="hist",
        random_state=42,
        n_jobs=4,
    )
    settings.update(params)
    model = Pipeline([("preprocessor", ColumnTransformer(steps)), ("model", XGBClassifier(**settings))])
    model.fit(matrix(train, cols), y)
    scores = logit(model.predict_proba(matrix(cal, cols))[:, 1])
    calibrator = LogisticRegression().fit(scores, cal.is_late.astype(int))
    candidate = dict(columns=cols, model=model, calibrator=calibrator)
    p = probability(candidate, matrix(val, cols))
    # Standardize threshold selection to the training prevalence under temporal shift.
    # Report and gate metrics below use the actual, unweighted observations.
    target = float(y.mean())
    observed = float(val.is_late.mean())
    weights = np.where(val.is_late == 1, target / observed, (1 - target) / (1 - observed))
    prec, rec, th = precision_recall_curve(val.is_late, p, sample_weight=weights)
    scores = 2 * prec[:-1] * rec[:-1] / np.maximum(prec[:-1] + rec[:-1], 1e-12)
    t = float(th[np.argmax(scores)])
    candidate.update(threshold=t, validation=metrics(val.is_late, p, t))
    return candidate


def _select(train, cal, val):
    groups = {"xgb_4": BASE, "xgb_16": FEATURES, "xgb_24": EXTENDED, "xgb_28": ROUTE}
    options = [
        {},
        dict(max_depth=3, n_estimators=200, min_child_weight=12, reg_lambda=10, scale_pos_weight=1.0),
        dict(max_depth=5, n_estimators=200, min_child_weight=10, reg_lambda=10, scale_pos_weight=1.0),
    ]
    candidates, trials = {}, {}
    for name, cols in groups.items():
        runs = [_fit(train, cal, val, cols, params) for params in options]
        trials[name] = [
            {
                "overrides": params,
                "pr_auc": c["validation"]["pr_auc"],
                "brier": c["validation"]["brier"],
            }
            for params, c in zip(options, runs)
        ]
        candidates[name] = max(runs, key=lambda c: c["validation"]["pr_auc"])
    selected = max(candidates, key=lambda n: candidates[n]["validation"]["pr_auc"])
    return candidates, selected, trials


def evaluate(frame):
    parts, cuts, audit = _partition(frame)
    train, cal, val, test = parts
    candidates, selected, trials = _select(train, cal, val)
    rate = float(train.is_late.mean())
    baseline = {
        n: metrics(f.is_late, np.full(len(f), rate), 0.5)
        for n, f in [("validation", val), ("test", test)]
    }
    v = candidates[selected]["validation"]
    gate = bool(
        v["pr_auc"] > baseline["validation"]["pr_auc"] and v["brier"] < baseline["validation"]["brier"]
    )
    comparison = {}
    for name, c in candidates.items():
        p = probability(c, matrix(test, c["columns"]))
        c["test_prob"] = p
        comparison[name] = dict(
            threshold=c["threshold"],
            validation=c["validation"],
            test=metrics(test.is_late, p, c["threshold"]),
        )
    report = dict(
        selected=selected,
        validation_research_gate=gate,
        cuts=cuts,
        eligible_orders=len(frame),
        split_counts={n: len(f) for n, f in zip(NAMES, parts)},
        split_late_rates={n: float(f.is_late.mean()) for n, f in zip(NAMES, parts)},
        baseline=baseline,
        models=comparison,
        operational_approved=False,
        wait_days=WAIT_DAYS,
        split_audit=audit,
        validation_trials=trials,
        threshold_policy="validation_f1_weighted_to_train_rate",
    )
    return report, candidates[selected], test
