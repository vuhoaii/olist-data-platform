import csv
from unittest.mock import MagicMock

import pytest
from src.pipelines import load_bronze, run_pipeline, import_predictions


def test_csv_wrong_header(tmp_path):
    path = tmp_path / 'bad.csv'
    path.write_text('wrong\nabc\n')
    with pytest.raises(ValueError, match='sai cấu trúc'):
        list(load_bronze.csv_frames(path, ['id']))


def test_csv_wrong_row_width(tmp_path):
    path = tmp_path / 'bad.csv'
    path.write_text('id,value\nabc\n')
    with pytest.raises(ValueError, match='sai số cột'):
        list(load_bronze.csv_frames(path, ['id', 'value']))


def test_csv_multiline_and_leading_zero(tmp_path):
    path = tmp_path / 'good.csv'
    path.write_text('id,value\n0001,"first\nsecond"\n')
    frame = next(load_bronze.csv_frames(path, ['id', 'value']))
    assert frame.iloc[0].tolist() == ['0001', 'first\nsecond']


def test_atomic_pipeline_rolls_back_on_dq(monkeypatch, tmp_path):
    engine = MagicMock()
    monkeypatch.setattr(run_pipeline, 'source_paths', lambda _: {})
    monkeypatch.setattr(run_pipeline, 'load_connection', lambda *_: {'orders': 1})
    sql = MagicMock()
    monkeypatch.setattr(run_pipeline, 'execute_sql_files', sql)
    monkeypatch.setattr(run_pipeline, 'check_connection', lambda _: ([('bad', 1)], []))
    with pytest.raises(RuntimeError, match='rolled back'):
        run_pipeline.refresh(engine, tmp_path)
    assert sql.call_count == 2
    assert engine.begin.return_value.__exit__.call_args.args[0] is RuntimeError


def test_atomic_pipeline_success(monkeypatch, tmp_path):
    engine = MagicMock()
    monkeypatch.setattr(run_pipeline, 'source_paths', lambda _: {})
    monkeypatch.setattr(run_pipeline, 'load_connection', lambda *_: {'orders': 1})
    monkeypatch.setattr(run_pipeline, 'execute_sql_files', MagicMock())
    monkeypatch.setattr(run_pipeline, 'check_connection', lambda _: ([], []))
    assert run_pipeline.refresh(engine, tmp_path)
    assert engine.begin.return_value.__exit__.call_args.args[0] is None


@pytest.mark.parametrize('row,valid', [
    (['o1', .7, .5, 1, 0, 'run1'], True),
    (['o1', 1.2, .5, 1, 0, 'run1'], False),
    (['o1', .7, .5, 0, 0, 'run1'], False),
    (['o1', .7, .5, 1, 2, 'run1'], False),
])
def test_prediction_input_validation(tmp_path, row, valid):
    path = tmp_path / 'pred.csv'
    with path.open('w', newline='') as handle:
        writer = csv.writer(handle)
        writer.writerow(import_predictions.COLUMNS)
        writer.writerow(row)
    if valid:
        assert len(import_predictions.read_predictions(path)) == 1
    else:
        with pytest.raises(ValueError):
            import_predictions.read_predictions(path)
