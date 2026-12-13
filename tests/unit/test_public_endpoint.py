import pytest

from app.domain.public_endpoint import PublicEndpoint
from app.domain.publication import RejectedAddress


def test_only_public_address_sets_are_eligible_for_connecting() -> None:
    assert PublicEndpoint.select(["1.1.1.1"]).address == "1.1.1.1"
    for invalid in (
        "127.0.0.1",
        "10.0.0.2",
        "169.254.169.254",
        "224.0.0.1",
        "::1",
        "::ffff:7f00:1",
        "64:ff9b::7f00:1",
        "fc00::1",
        "2002:7f00:1::",
    ):
        with pytest.raises(RejectedAddress):
            PublicEndpoint.select(["1.1.1.1", invalid])
