
import csv
import tempfile
import unittest

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from engine.ingest.sheet_profiler import profile_csv
from engine.ingest.sheet_ranker import rank_sheets


class TestCSVProfiling(unittest.TestCase):

    @patch("engine.ingest.sheet_profiler.classify_candidates")
    def test_csv_profiling_and_ranking(self, mock_classify):

        mock_classify.return_value = {
            "success": True,
            "warning": None,
            "classifications": {
                "candidate_1": SimpleNamespace(
                    classification="table_header",
                    confidence="high",
                    reason="Valid table header"
                )
            }
        }

        with tempfile.TemporaryDirectory() as temp_dir:
            csv_path = Path(temp_dir) / "sales.csv"

            with csv_path.open(
                "w",
                newline="",
                encoding="utf-8"
            ) as file:
                writer = csv.writer(file)

                writer.writerow([
                    "Date", "Product", "Quantity", "Revenue"
                ])
                writer.writerow([
                    "2026-12-01", "Laptop", "5", "250000"
                ])
                writer.writerow([
                    "2026-12-02", "Mouse", "20", "10000"
                ])
                writer.writerow([
                    "2026-12-03", "Keyboard", "10", "15000"
                ])
                writer.writerow([
                    "2026-12-04", "Monitor", "3", "45000"
                ])

            profiles = profile_csv(str(csv_path))

            self.assertEqual(len(profiles), 1)

            profile = profiles[0]

            self.assertEqual(profile.sheet_name, "sales")
            self.assertEqual(profile.header_row, 1)
            self.assertEqual(profile.data_row_count, 4)

            self.assertEqual(
                profile.column_types,
                {
                    "Date": "date",
                    "Product": "text",
                    "Quantity": "numeric",
                    "Revenue": "numeric",
                }
            )

            self.assertEqual(
                profile.table_detection_status,
                "success"
            )

            self.assertEqual(len(profile.table_regions), 1)

            ranking = rank_sheets(profiles)

            self.assertEqual(len(ranking), 1)
            self.assertEqual(ranking[0]["sheet_name"], "sales")
            self.assertTrue(ranking[0]["recommended"])
            self.assertGreaterEqual(ranking[0]["score"], 45)

        print("CSV profiling and ranking test passed!")


if __name__ == "__main__":
    unittest.main()
