"""Правила выбора адреса внешней публикации."""

from collections.abc import Sequence
from dataclasses import dataclass
from ipaddress import IPv6Address, IPv6Network, ip_address
from typing import Self

from app.domain.publication import RejectedAddress

UNICAST = IPv6Network("2000::/3")


@dataclass(frozen=True, slots=True)
class PublicEndpoint:
    address: str

    def __post_init__(self) -> None:
        try:
            ip = ip_address(self.address)
        except ValueError as error:
            raise RejectedAddress() from error
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback:
            raise RejectedAddress()
        if isinstance(ip, IPv6Address) and (
            ip not in UNICAST or ip.sixtofour or ip.teredo or ip.scope_id
        ):
            raise RejectedAddress()

    @classmethod
    def select(cls, addresses: Sequence[str]) -> Self:
        """Все адреса одного имени должны быть публичными."""
        if not addresses:
            raise RejectedAddress()
        candidates = tuple(cls(value) for value in addresses)
        return candidates[0]
