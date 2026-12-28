"""The mocked test that passes on both versions."""

from unittest.mock import Mock

import store


def test_delete_all_deletes_every_note():
    backend = Mock()
    backend.list.side_effect = [["1", "2", "3"], []]
    assert store.Notes(backend).delete_all("ana") == "deleted"
    backend.delete.assert_called_once_with(["1", "2", "3"])
