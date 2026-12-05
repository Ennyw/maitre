"""CSV exports from other review tools: columns are recognised, answered reviews are filed, nothing is imported twice."""
import os, sys, tempfile, time, unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from maitre import importer
from test_trust import make


def day(n):
    return (datetime.now(timezone.utc) - timedelta(days=n)).strftime("%d/%m/%Y %H:%M")


def export(rows, head="Review ID,Reviewer Name,Star Rating,Review Text,Review Date,Source,Response"):
    return (head + "\n" + "\n".join(rows)).encode("utf-8-sig")


class T(unittest.TestCase):
    def test_columns_are_recognised_by_name(self):
        cols = importer.map_columns(["Review ID", "Reviewer Name", "Star Rating", "Review Text", "Review Date", "Response"])
        self.assertEqual(cols["rating"], "Star Rating")
        self.assertEqual(cols["text"], "Review Text")
        self.assertEqual(cols["reply"], "Response")

    def test_new_reviews_are_drafted_and_answered_ones_filed(self):
        svc = make()
        raw = export([f'r1,Hannah,5,"Lovely, thank you",{day(1)},Google,',
                      f'r2,Gareth,2,Cold chips,{day(2)},Google,',
                      f'r3,Sam,5,Great night out,{day(3)},Google,"Thanks Sam, see you again soon!"'])
        n = importer.import_bytes(svc, raw)
        self.assertEqual((n["new"], n["replied"]), (2, 1))
        self.assertEqual(len(svc.db.pending()), 2)
        self.assertEqual(svc.db.by_source("csv-r3")["status"], "replied_on_google")
        self.assertEqual(svc.db.count_examples("past"), 1)            # the team's own reply is kept to learn from

    def test_importing_twice_adds_nothing(self):
        svc = make()
        raw = export([f"r1,Hannah,5,Lovely,{day(1)},Google,"])
        importer.import_bytes(svc, raw)
        n = importer.import_bytes(svc, raw)
        self.assertEqual((n["new"], n["known"]), (0, 1))

    def test_a_later_export_closes_reviews_that_were_replied_to(self):
        svc = make()
        importer.import_bytes(svc, export([f"r1,Hannah,5,Lovely,{day(1)},Google,"]))
        self.assertEqual(len(svc.db.pending()), 1)
        n = importer.import_bytes(svc, export([f"r1,Hannah,5,Lovely,{day(1)},Google,Thank you Hannah, lovely to see you"]))
        self.assertEqual(n["replied"], 1)
        self.assertEqual(len(svc.db.pending()), 0)

    def test_old_reviews_are_not_drafted(self):
        n = importer.import_bytes(make(), export([f"r1,Old,4,Fine,{day(200)},Google,"]))
        self.assertEqual((n["new"], n["old"]), (0, 1))

    def test_semicolons_and_uk_dates_work(self):
        raw = f"Name;Rating;Comment;Date\nAnn;4 stars;Nice;{day(1)}".encode("cp1252")
        self.assertEqual(importer.import_bytes(make(), raw)["new"], 1)

    def test_unrecognised_file_explains_itself(self):
        with self.assertRaises(ValueError) as e:
            importer.import_bytes(make(), b"Foo,Bar\n1,2\n")
        self.assertIn("Foo", str(e.exception))

    def test_inbox_folder_is_picked_up_then_filed(self):
        svc, folder = make(), Path(tempfile.mkdtemp())
        (folder / "weekly.csv").write_bytes(export([f"r1,Hannah,5,Lovely,{day(1)},Google,"]))
        (folder / "junk.csv").write_bytes(b"Foo,Bar\n1,2\n")
        done = dict(importer.scan_inbox(svc, folder, settle_seconds=0))
        self.assertIn("1 new", done["weekly.csv"])
        self.assertIn("Could not find", done["junk.csv"])
        self.assertEqual(list(folder.glob("*.csv")), [])
        self.assertEqual(len(list((folder / "done").glob("*"))), 1)
        self.assertEqual(len(list((folder / "failed").glob("*"))), 1)

    def test_a_file_still_being_written_is_left_alone(self):
        svc, folder = make(), Path(tempfile.mkdtemp())
        (folder / "x.csv").write_bytes(export([f"r1,Hannah,5,Lovely,{day(1)},Google,"]))
        self.assertEqual(importer.scan_inbox(svc, folder, settle_seconds=60), [])
        self.assertTrue((folder / "x.csv").exists())


if __name__ == "__main__":
    unittest.main()
