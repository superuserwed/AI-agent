import unittest

from supervisor import allowed_actions, task_summary


class GateTests(unittest.TestCase):
    def test_deduplicate_and_gate(self):
        materials = [
            {
                "source": {
                    "sourceId": str(i),
                    "title": str(i),
                    "publisher": p,
                    "published": "2026-01-01",
                    "kind": "research-report",
                }
            }
            for i, p in enumerate(["华龙证券", "华龙证券股份有限公司", "浙商证券", "长江证券"])
        ]
        state = {
            "stage": "parse",
            "material_buffer": materials,
            "evidence": [{"sourceId": str(i), "text": "正文"} for i in range(4)],
            "attempts": {"parse": 2, "supplement": 1},
            "generate_draft": True,
            "chapters": ["company"],
        }
        self.assertEqual(task_summary(state)["qualified_report_count"], 3)
        self.assertEqual(allowed_actions(state), ["stop"])

    def test_iteration_cap(self):
        self.assertEqual(
            allowed_actions({"stage": "start", "supervisor_events": [{}] * 20}), ["stop"]
        )


if __name__ == "__main__":
    unittest.main()
