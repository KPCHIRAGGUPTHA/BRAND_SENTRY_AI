import pytest

from gst.rules import default_rules


@pytest.fixture
def rules():
    return default_rules()
