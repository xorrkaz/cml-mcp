# Copyright (c) 2025-2026  Cisco Systems, Inc.
# All rights reserved.

import pytest
from fastmcp.exceptions import ToolError

from cml_mcp.tools.labs import _validate_lab_associations

USER_ID = "90f84e38-a71c-4d57-8d90-00fa8a197385"


def test_valid_permission_entry_is_accepted():
    _validate_lab_associations([{"id": USER_ID, "permissions": ["LAB_VIEW"]}], "user")


@pytest.mark.parametrize("bad_id", ["not-a-uuid", USER_ID + "x", USER_ID + "\n", 42])
def test_bad_permission_id_is_rejected(bad_id):
    with pytest.raises(ToolError, match="must be a UUID4"):
        _validate_lab_associations([{"id": bad_id, "permissions": ["LAB_VIEW"]}], "user")
