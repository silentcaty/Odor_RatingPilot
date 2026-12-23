"""Material history tests using only temporary, synthetic session folders."""
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from records import LEGACY, export_index, read_record, scan


class RecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.real = self.root / "真实实验"
        self.demo = self.root / "演示"
        self.run = self.real / "Folder01" / "run1"
        self.run.mkdir(parents=True)

    def save(self, folder, filename="session.json", **fields):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / filename).write_text(json.dumps(fields, ensure_ascii=False), encoding="utf-8")

    def test_same_name_different_ids_and_separate_categories(self):
        self.save(self.run, config=dict(material_profile=dict(id="v1", name="复测")))
        self.save(self.run.parent / "run2", profile_id="v2", profile_name="复测")
        self.save(self.demo / "Folder01" / "run1", profile_name="复测")
        a, b = scan(self.real)
        demo, = scan(self.demo)
        self.assertEqual([a.version, b.version, demo.version], ["复测"] * 3)
        self.assertEqual({a.version_id, b.version_id}, {"v1", "v2"})
        self.assertEqual(len({a.version_key, b.version_key, demo.version_key}), 3)

    def test_legacy_error_still_has_its_own_manifest_and_both_identifiers(self):
        self.save(self.run, participant="Lab 01", config=dict(batch="A"), status="error",
                  trials=[], odor_manifest=[dict(channel=10, odor_id="X10", operator_label="乙"),
                                            dict(channel=2, odor_id="X02", operator_label="甲")])
        row, = scan(self.real)
        self.assertEqual((row.participant, row.folder_id), ("Lab 01", "Folder01"))
        self.assertTrue(row.matches(" lab 01 ") and row.matches("folder01"))
        self.assertEqual((row.version, row.version_id, row.batch, row.state), (LEGACY, "", "A", "出错"))
        self.assertEqual(row.materials, (("CH2", "", "X02", "甲", "", ""),
                                         ("CH10", "", "X10", "乙", "", "")))

    def test_damaged_or_conflicting_records_do_not_hide_other_runs(self):
        (self.run / "session.json").write_bytes(b"{")
        self.save(self.run.parent / "conflict", profile_id="v1", config=dict(active_profile="v2"))
        self.save(self.run.parent / "ok", status="completed", shutdown_error="warning")
        rows = {r.folder.name: r for r in scan(self.real)}
        for name in ("run1", "conflict"):
            self.assertTrue(rows[name].notice)
            self.assertEqual(rows[name].version_id, "")
        self.assertEqual(rows["ok"].state, "已完成")
        self.assertTrue(rows["ok"].notice)

    def test_latest_readable_recovery_wins_without_changing_files(self):
        self.save(self.run, status="started", saved_at="2026-01-01")
        self.save(self.run, "session.recovery_a.json", status="completed", saved_at="2026-01-02")
        (self.run / "session.recovery_b.json").write_bytes(b"broken")
        before = {p: p.read_bytes() for p in self.run.iterdir()}
        row, = scan(self.real)
        self.assertEqual(row.state, "已完成")
        self.assertIn("恢复", row.notice)
        self.assertEqual({p: p.read_bytes() for p in self.run.iterdir()}, before)

    def test_material_sheet_fallback_excludes_empty_bottles_and_air(self):
        (self.run / "session.json").write_bytes(b"broken")
        (self.run / "materials.csv").write_text(
            "版本 ID,版本名称,批次,通道,瓶号,用途,材料编号,材料名称,浓度,单位\n"
            "v3,试配,II,CH1,C1,评分气味,X01,材料甲,5,%\n"
            "v3,试配,II,CH2,C2,空瓶,,空瓶,,\n"
            "v3,试配,II,CH12,D6,清洁空气,,清洁空气,,\n", encoding="utf-8-sig")
        row = read_record(self.run)
        self.assertEqual((row.version_id, row.version, row.batch), ("v3", "试配", "II"))
        self.assertEqual(row.materials, (("CH1", "C1", "X01", "材料甲", "5", "%"),))
        self.assertTrue(row.notice)
        self.assertNotEqual(row.state, "已完成")

    def test_trial_fallback_collapses_repeats_and_flags_conflicts(self):
        path = self.run / "trials.csv"
        line = "Test,dimensions,v4,复测,I,1,X01,材料甲\n"
        header = "participant,mode,profile_id,profile_name,batch,channel,odor_id,operator_label\n"
        path.write_text(header + line * 2, encoding="utf-8")
        row = read_record(self.run)
        self.assertEqual((row.participant, row.version_id, len(row.materials)), ("Test", "v4", 1))
        self.assertTrue(row.notice)
        path.write_text(header + line + line.replace("材料甲", "材料乙"), encoding="utf-8")
        self.assertFalse(read_record(self.run).materials)

    def test_index_excludes_answers_escapes_formulas_and_never_overwrites(self):
        self.save(self.run, participant=" =1+1", profile_name="+2", profile_id="-3", batch="@x",
                  responses=[dict(selected_label="私人作答")],
                  trials=[dict(channel=1, operator_label="材料甲", odor_intensity="私密分数")])
        path = self.root / "索引.csv"
        export_index(path, scan(self.real))
        with path.open(encoding="utf-8-sig", newline="") as stream:
            row, = csv.DictReader(stream)
        self.assertEqual(row["类别"], "真实实验")
        self.assertIn("材料甲", row["本批记录的气味材料"])
        self.assertEqual([row[k] for k in ("记录内编号", "材料版本", "版本 ID", "批次")],
                         ["'=1+1", "'+2", "'-3", "'@x"])
        before = path.read_text(encoding="utf-8-sig")
        self.assertNotIn("私人作答", before)
        self.assertNotIn("私密分数", before)
        with self.assertRaises(FileExistsError):
            export_index(path, [])
        self.assertEqual(path.read_text(encoding="utf-8-sig"), before)


if __name__ == "__main__":
    unittest.main()
