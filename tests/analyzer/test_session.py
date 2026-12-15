# This file is part of a software collection for data acquisition (matr1x).
# Copyright (C) 2006-2026 matr1x developers
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
"""Test the headless analysis session and its journal."""

import json
from pathlib import Path
from types import MappingProxyType

import pytest

from matr1x.analyzer import AnalysisSession
from matr1x.analyzer.journal import ActionRecord, Journal


def test_load_records_serializable_call(data_dir: Path):
    """Load a file and record the call with serializable arguments."""
    path = str(data_dir / "random_test.ma8")
    session = AnalysisSession()
    dataset_id = session.load(path)

    assert dataset_id == "random_test"
    assert session.dataset(dataset_id).source == data_dir / "random_test.ma8"
    assert session.columns(dataset_id)[-1].unit == "s"
    assert len(session.journal) == 1

    record = session.journal.records[0]
    assert record.method == "load"
    assert record.args == (path,)
    assert record.kwargs == {}
    assert record.timestamp.tzinfo is not None
    assert record.call == f"load({path!r})"
    json.dumps([record.args[0], dict(record.kwargs)])
    assert list(session.journal) == [record]


def test_accessors_are_not_recorded(data_dir: Path):
    """Read datasets and columns without extending the journal."""
    session = AnalysisSession()
    dataset_id = session.load(str(data_dir / "random_test.ma8"))
    assert dataset_id in session.datasets
    assert session.dataset(dataset_id).dataset_id == dataset_id
    assert session.columns(dataset_id)
    assert len(session.journal) == 1


def test_notifications_and_close(data_dir: Path):
    """Notify observers and record dataset closing."""
    session = AnalysisSession()
    calls = []
    session.changed.append(lambda: calls.append("changed"))
    dataset_id = session.load(data_dir / "random_test.ma8")
    assert calls == ["changed"]
    session.close_dataset(dataset_id)
    assert calls == ["changed", "changed"]
    assert session.datasets == {}
    assert [record.method for record in session.journal] == ["load", "close_dataset"]
    with pytest.raises(KeyError, match="available: none"):
        session.dataset(dataset_id)


def test_recording_can_be_disabled(data_dir: Path):
    """Keep the API working without extending the journal."""
    session = AnalysisSession(record=False)
    calls = []
    session.changed.append(lambda: calls.append("changed"))
    dataset_id = session.load(data_dir / "random_test.ma8")
    session.close_dataset(dataset_id)
    assert calls == ["changed", "changed"]
    assert len(session.journal) == 0


def test_named_loader_and_errors(data_dir: Path):
    """Select loaders by name and reject unknown names."""
    session = AnalysisSession()
    path = data_dir / "random_test.ma8"
    assert session.load(path, loader="Matrix ASCII data") == "random_test"
    with pytest.raises(ValueError, match="loader 'missing' is not registered"):
        session.load(path, loader="missing")
    with pytest.raises(KeyError, match="not open"):
        session.close_dataset("missing")


def test_action_record_is_frozen():
    """Freeze recorded arguments and render a readable call."""
    path = Path("sample.ma6")
    record = ActionRecord("load", (path,), {"loader": "matrix"})
    assert record.args == (path,)
    assert record.kwargs == {"loader": "matrix"}
    assert record.call == f"load({path!r}, loader='matrix')"
    assert isinstance(record.kwargs, MappingProxyType)


def test_journal_records_and_clears_actions():
    """Store recorded actions in order and clear them on request."""
    journal = Journal()
    first = ActionRecord("load")
    second = ActionRecord("close_dataset")
    journal.append(first)
    journal.append(second)
    assert journal.records == (first, second)
    journal.clear()
    assert len(journal) == 0
    assert list(journal) == []


def test_datasets_with_same_stem_stay_open(data_dir: Path, tmp_path: Path):
    """Keep datasets from files with the same name under distinct ids."""
    source = data_dir / "random_test.ma8"
    paths = (tmp_path / "first" / "sample.ma8", tmp_path / "second" / "sample.ma8")
    for path in paths:
        path.parent.mkdir()
        path.write_bytes(source.read_bytes())
    session = AnalysisSession()
    assert session.load(paths[0]) == "sample"
    assert session.load(paths[1]) == "sample-2"
    assert session.datasets["sample"].source == paths[0]
    assert session.datasets["sample-2"].source == paths[1]


def test_repeated_loads_get_unique_ids_and_replay(data_dir: Path):
    """Give repeated loads unique ids and reproduce them on replay."""
    path = data_dir / "random_test.ma8"
    session = AnalysisSession()
    assert [session.load(path), session.load(path)] == ["random_test", "random_test-2"]
    assert [record.method for record in session.journal] == ["load", "load"]
    assert session.journal.records[1].args == (path,)

    replay = AnalysisSession()
    assert [replay.load(path), replay.load(path)] == ["random_test", "random_test-2"]
