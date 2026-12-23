"""Read saved session identities, without consulting today's configuration or answers."""
from __future__ import annotations

import csv
from dataclasses import dataclass
import json
from pathlib import Path


STATES = {"completed": "已完成", "started": "未完成", "error": "出错", "aborted": "已中止"}
TASKS = {"dimensions": "四维评分", "memory": "评分与记忆"}
LEGACY = "未记录版本"


@dataclass
class Record:
    folder: Path
    participant: str
    started: str = ""
    batch: str = ""
    task: str = ""
    state: str = "待核对"
    version_id: str = ""
    name: str = ""
    materials: tuple = ()
    notice: str = ""

    @property
    def version(self):
        return self.name or self.version_id or LEGACY

    @property
    def folder_id(self):
        return self.folder.parent.name

    @property
    def date(self):
        return self.started[:19].replace("T", " ")

    @property
    def version_key(self):
        # A name alone is never evidence of a match to a version with an ID.
        return (self.version_id, "" if self.version_id else self.name)

    def matches(self, query):
        return any(query.strip().casefold() in value.casefold() for value in
                   (self.participant, self.folder_id, self.name, self.version_id))


def _one(*values):
    values = {str(v).strip() for v in values if v is not None and str(v).strip()}
    if len(values) > 1:
        raise ValueError("记录中的字段不一致")
    return next(iter(values), "")


def _rows(table):
    with table.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _fallback(folder):
    """A partial export is useful for identification, never proof of completion."""
    table = folder / "materials.csv"
    if table.is_file():
        rows = _rows(table)
        return dict(profile_id=_one(*(r.get("版本 ID") for r in rows)),
                    profile_name=_one(*(r.get("版本名称") for r in rows)),
                    batch=_one(*(r.get("批次") for r in rows)),
                    odor_manifest=[dict(channel=r.get("通道"), bottle_id=r.get("瓶号"),
                                        odor_id=r.get("材料编号"), operator_label=r.get("材料名称"),
                                        concentration=r.get("浓度"), unit=r.get("单位"))
                                   for r in rows if r.get("用途") == "评分气味"])
    rows = _rows(folder / "trials.csv")
    return dict(participant=_one(*(r.get("participant") for r in rows)),
                mode=_one(*(r.get("mode") for r in rows)), trials=rows)


def _snapshot(folder):
    # Prefer a more recent complete recovery after a sharing violation.
    sources = [folder / "session.json", *folder.glob("session.recovery_*.json")]
    latest = None
    note = ""
    for source in sources:
        try:
            data = json.loads(source.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError, RecursionError):
            continue
        if not isinstance(data, dict) or not data:
            continue
        if latest is None or str(data.get("saved_at", "")) > str(latest.get("saved_at", "")):
            latest = data
            note = "来自恢复文件，请核对" if source != sources[0] else ""
    if latest is None:
        return _fallback(folder), "缺少可读的完整记录，仅显示 CSV 中的材料"
    return latest, note


def read_record(folder):
    """One row per run, including failures with zero trials and old unversioned runs."""
    folder = Path(folder)
    try:
        data, notice = _snapshot(folder)
        cfg = data.get("config") or {}
        profile = cfg.get("material_profile") or {}
        manifest = data.get("odor_manifest") or data.get("trials") or []
        version_id = _one(data.get("profile_id"), profile.get("id"), cfg.get("active_profile"),
                          *(r.get("profile_id") for r in manifest))
        name = _one(data.get("profile_name"), profile.get("name"),
                    *(r.get("profile_name") for r in manifest))
        batch = _one(data.get("batch"), cfg.get("batch"), *(r.get("batch") for r in manifest))
        materials = {}
        for item in manifest:
            channel = _one(item.get("channel")).upper()
            if channel.startswith("CH"):
                channel = channel[2:]
            number = int(channel)
            fields = tuple(_one(item.get(k)) for k in
                           ("bottle_id", "odor_id", "operator_label", "concentration", "unit"))
            if materials.setdefault(number, fields) != fields:
                raise ValueError("同一通道的材料不一致")
        if data.get("shutdown_error"):
            notice = "退出设备时有警告，请核对" + (" · " + notice if notice else "")
        return Record(folder, _one(data.get("participant")) or folder.parent.name,
                      _one(data.get("started_at")), batch, TASKS.get(data.get("mode"), ""),
                      STATES.get(data.get("status"), "待核对"), version_id, name,
                      tuple((f"CH{n}", *materials[n]) for n in sorted(materials)), notice)
    except (OSError, ValueError, TypeError, AttributeError, csv.Error, OverflowError):
        return Record(folder, folder.parent.name, notice="记录缺失、损坏或字段冲突，请打开文件夹核对")


def scan(directory):
    """Read only data/<category>/<participant>/<run>, never the instrument logs."""
    directory = Path(directory)
    if not directory.exists():
        return []
    records = []
    for subject in directory.iterdir():
        if not subject.is_dir() or subject.is_symlink():
            continue
        for folder in subject.iterdir():
            if folder.is_dir() and not folder.is_symlink():
                records.append(read_record(folder))
    return sorted(records, key=lambda r: r.started or r.folder.name, reverse=True)


def export_index(path, records):
    """Create a local Excel-readable index, keeping all saved answers out of it."""
    with Path(path).open("x", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["类别", "文件夹编号", "记录内编号", "开始时间", "材料版本", "版本 ID", "批次",
                         "任务", "状态", "提示", "本批记录的气味材料", "本次文件夹"])
        for r in records:
            materials = " / ".join(f"{ch} {code} {label} {conc}{unit}".strip()
                                   for ch, _, code, label, conc, unit in r.materials)
            values = (r.folder.parents[1].name, r.folder_id, r.participant, r.date, r.version,
                      r.version_id, r.batch, r.task, r.state, r.notice, materials, str(r.folder))
            writer.writerow(["'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v
                             for v in values])
