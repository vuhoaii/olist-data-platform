"""Local unit/static tests. These do not substitute for PostgreSQL or cloud execution."""
import ast
import csv
import json
from unittest.mock import MagicMock

import pandas as pd
import pytest

from src.pipelines import load_bronze, run_gold, validate_gold
from src.utils.db_utils import PROJECT_ROOT


def test_bronze_missing_file_fails_before_transaction(tmp_path):
    engine = MagicMock()
    with pytest.raises(FileNotFoundError, match='olist_orders_dataset.csv'):
        load_bronze.load(engine, tmp_path)
    engine.begin.assert_not_called()


def seed_files(tmp_path, empty_last=False):
    for i, (table, name) in enumerate(load_bronze.FILES_TO_LOAD.items()):
        cols = load_bronze.CSV_COLUMNS[table]
        with (tmp_path / name).open('w', newline='') as f:
            writer = csv.writer(f)
            writer.writerow(cols)
            if not (empty_last and i == 8):
                writer.writerow(['0001'] * len(cols))


def test_bronze_uses_one_transaction_and_appends(tmp_path, monkeypatch):
    seed_files(tmp_path)
    engine = MagicMock()
    conn = engine.begin.return_value.__enter__.return_value
    sql = MagicMock()
    monkeypatch.setattr(load_bronze, 'execute_sql_files', sql)
    calls = []
    def capture(frame, table, connection, **kwargs):
        calls.append((table, connection, kwargs, frame.iloc[0, 0]))
    monkeypatch.setattr(pd.DataFrame, 'to_sql', capture)
    load_bronze.load(engine, tmp_path)
    engine.begin.assert_called_once()
    sql.assert_called_once_with(conn, ['sql/bronze/create_tables.sql'])
    commands = [call.args[0] for call in conn.exec_driver_sql.call_args_list]
    assert [c for c in commands if c.startswith("TRUNCATE TABLE bronze.")] == [f"TRUNCATE TABLE bronze.{table}" for table in load_bronze.FILES_TO_LOAD]
    assert commands[-2:] == ["DROP TABLE IF EXISTS ml.historical_predictions", "DROP TABLE IF EXISTS ml.current_evaluation"]
    assert len(calls) == len(load_bronze.FILES_TO_LOAD)
    assert conn.exec_driver_sql.call_args_list[0].args == ("SELECT pg_advisory_xact_lock(20261205)",)
    assert all(c[1] is conn and c[2]['if_exists'] == 'append' and c[3] == '0001' for c in calls)


def test_bronze_empty_file_fails_transaction(tmp_path, monkeypatch):
    seed_files(tmp_path, empty_last=True)
    engine = MagicMock()
    monkeypatch.setattr(load_bronze, 'execute_sql_files', MagicMock())
    monkeypatch.setattr(pd.DataFrame, 'to_sql', MagicMock())
    with pytest.raises(ValueError, match='CSV rỗng'):
        load_bronze.load(engine, tmp_path)
    assert engine.begin.return_value.__exit__.call_args.args[0] is ValueError


def test_gold_quality_failure_exits_transaction(monkeypatch):
    engine = MagicMock()
    monkeypatch.setattr(run_gold, 'get_db_engine', lambda: engine)
    monkeypatch.setattr(run_gold, 'execute_sql_files', MagicMock())
    monkeypatch.setattr(run_gold, 'check_connection', lambda conn: ([('invalid', 1)], []))
    with pytest.raises(RuntimeError, match='rollback'):
        run_gold.main()
    assert engine.begin.return_value.__exit__.call_args.args[0] is RuntimeError
    engine.dispose.assert_called_once()


def test_validation_threshold():
    conn = MagicMock()
    # 1000 orders; one anomaly is tolerated, two are not. Structural violations fail.
    conn.execute.return_value.scalar.side_effect = [1000] + [1 if i == 0 else 0 for i in range(len(validate_gold.CHECKS)-2)] + [1,2]
    failures, warnings = validate_gold.check_connection(conn)
    assert len(failures) == 2
    assert len(warnings) == 1


@pytest.mark.parametrize('path', sorted((PROJECT_ROOT / 'databricks/notebooks').glob('*.ipynb')))
def test_notebook_python_syntax(path):
    notebook = json.loads(path.read_text(encoding="utf-8"))
    for cell in notebook['cells']:
        if cell['cell_type'] == 'code':
            source = ''.join(cell['source'])
            ast.parse('\n'.join(line for line in source.splitlines() if not line.startswith('%')))


def test_bronze_cloud_no_destructive_reset():
    path = PROJECT_ROOT / 'databricks/notebooks/01_Olist_Bronze_v2.ipynb'
    source = '\n'.join(''.join(c['source']) for c in json.loads(path.read_text(encoding="utf-8"))['cells'])
    assert 'DROP TABLE' not in source
    assert 'dbutils.fs.rm(' not in source
