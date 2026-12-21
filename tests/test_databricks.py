"""Keep the Job definition and the notebooks in the repository in sync."""

import ast
import json

import yaml

from src.utils.db_utils import PROJECT_ROOT

NOTEBOOKS = PROJECT_ROOT / "databricks" / "notebooks"
TASKS = {
    "bronze": "01_Olist_Bronze_v2",
    "silver": "02_Olist_Silver",
    "gold": "04_Olist_Gold_v2",
    "mlflow": "03_Olist_MLflow",
}


def test_serverless_job_chain():
    config = yaml.safe_load((PROJECT_ROOT / "databricks.yml").read_text(encoding="utf-8"))
    job = config["resources"]["jobs"]["olist_pipeline_job"]
    assert job["schedule"]["pause_status"] == "PAUSED"
    assert job["max_concurrent_runs"] == 1
    assert [task["task_key"] for task in job["tasks"]] == list(TASKS)
    prev = []
    for task in job["tasks"]:
        key = task["task_key"]
        assert task.get("depends_on", []) == prev
        assert task.get("run_if", "ALL_SUCCESS") == "ALL_SUCCESS"
        assert not {"existing_cluster_id", "new_cluster", "job_cluster_key"}.intersection(task)
        target = task["notebook_task"]
        path = PROJECT_ROOT / target["notebook_path"]
        assert path == NOTEBOOKS / (TASKS[key] + ".ipynb")
        code = path.read_text(encoding="utf-8")
        for widget, value in target["base_parameters"].items():
            assert widget in code and "${var.olist_catalog}" in value
        prev = [{"task_key": key}]


def test_six_clean_notebooks():
    expected = {*TASKS.values(), "00_Olist_Setup", "05_Olist_Check_Ready"}
    assert {p.stem for p in NOTEBOOKS.glob("*.ipynb")} == expected
    for name in expected:
        nb = json.loads((NOTEBOOKS / f"{name}.ipynb").read_text(encoding="utf-8"))
        assert nb["nbformat"] == 4 and nb["cells"]
        assert all(not cell.get("outputs") for cell in nb["cells"])


def test_offline_reference_counts():
    reference = json.loads((PROJECT_ROOT / "docs/SOURCE_AUDIT.json").read_text(encoding="utf-8"))
    check = json.loads((NOTEBOOKS / "05_Olist_Check_Ready.ipynb").read_text(encoding="utf-8"))
    cell = next(c for c in check["cells"] if c["cell_type"] == "code")
    assignment = ast.parse("".join(cell["source"])).body[0]
    snapshot = json.loads(ast.literal_eval(assignment.value))
    for key, source in {
        "orders": "orders",
        "items": "order_items",
        "customers": "customers",
        "payments": "order_payments",
        "products": "products",
        "sellers": "sellers",
    }.items():
        assert snapshot[key][0] == reference["sources"][source]["rows"]
    assert snapshot["calendar"][0] == reference["reference"]["dim_date"]
    assert len(snapshot) == 7
