import hashlib
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from tools.financial_model_tools import (
    formualizer_financial_spreadsheet,
    shortcut_financial_model,
)


class FinancialModelToolTests(unittest.TestCase):
    def test_shortcut_is_suspended(self):
        self.assertEqual(shortcut_financial_model.invoke({})["status"], "suspended")

    def test_recalculate_sample_on_copy(self):
        fixture = (
            Path(__file__).resolve().parents[2]
            / "skills"
            / "research-v2.4"
            / "scripts"
            / "_fixtures"
            / "三表模型_样例_合规.xlsx"
        )
        self.assertTrue(fixture.exists())
        digest = hashlib.sha256(fixture.read_bytes()).hexdigest()
        with (
            tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temp,
            patch("tools.financial_model_tools.OUTPUT", Path(temp)),
        ):
            inspect = formualizer_financial_spreadsheet.invoke(
                {"action": "inspect", "input_path": str(fixture)}
            )
            self.assertEqual(
                [s["name"] for s in inspect["sheets"]], ["Assumptions", "PL", "BS", "CF", "Checks"]
            )
            result = formualizer_financial_spreadsheet.invoke(
                {"action": "recalculate", "input_path": str(fixture), "output_name": "result.xlsx"}
            )
            self.assertEqual(result["status"], "ok")
            self.assertGreater(result["formula_cells"], 0)
            self.assertEqual(result["error_cells"], 0)
            out = Path(result["output_path"])
            wb = load_workbook(out, read_only=True, data_only=False)
            self.assertEqual(wb.sheetnames, ["Assumptions", "PL", "BS", "CF", "Checks"])
            wb.close()
            with self.assertRaises(ValueError):
                formualizer_financial_spreadsheet.invoke(
                    {
                        "action": "recalculate",
                        "input_path": str(fixture),
                        "output_name": "result.xlsx",
                    }
                )
        self.assertEqual(hashlib.sha256(fixture.read_bytes()).hexdigest(), digest)
