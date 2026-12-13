import json
import re
from pathlib import Path, PurePath
from typing import Literal, assert_never, get_args

import pytest

from vex_checks.adapters.driven.syft_sbom_reader import SyftSbomReader
from vex_checks.domain.broken_input_error import BrokenInputError
from vex_checks.domain.sbom_components import DeclaredComponent, DpkgPackage

type _SbomRead = Literal["dpkg-packages", "declared-components"]

_READS = pytest.mark.parametrize("read", get_args(_SbomRead.__value__))


def _read(read: _SbomRead, *, sbom_path: PurePath) -> object:
    """``sbom_path`` read by the reader's method ``read`` names."""
    match read:
        case "dpkg-packages":
            return SyftSbomReader().read_dpkg_packages(sbom_path)
        case "declared-components":
            return SyftSbomReader().read_declared_components(sbom_path)
        case _:  # pragma: no cover
            assert_never(read)


def _write_sbom(tmp_path: Path, *, artifacts: list[dict[str, str]]) -> Path:
    path = tmp_path / "sbom.syft.json"
    path.write_text(json.dumps({"artifacts": artifacts}))
    return path


def test_read_dpkg_packages_keeps_only_deb_artifacts(tmp_path: Path) -> None:
    # aMule is compiled by us and declared by hand, so Syft types it "UnknownPackage", not "deb".
    path = _write_sbom(
        tmp_path,
        artifacts=[
            {"type": "deb", "name": "libcurl4t64", "version": "8.14.1-2"},
            {"type": "deb", "name": "zlib1g", "version": "1:1.3.dfsg+really1.3.1-1"},
            {"type": "UnknownPackage", "name": "amule", "version": "3.1.0"},
            {"type": "python", "name": "packaging", "version": "24.0"},
        ],
    )
    assert SyftSbomReader().read_dpkg_packages(path) == [
        DpkgPackage(name="libcurl4t64", version="8.14.1-2"),
        DpkgPackage(name="zlib1g", version="1:1.3.dfsg+really1.3.1-1"),
    ]


def test_read_declared_components_keeps_only_generic_purl_artifacts(tmp_path: Path) -> None:
    # The real shape of the hand-declared aMule artifact, as Syft 1.52 emits it.
    path = _write_sbom(
        tmp_path,
        artifacts=[
            {
                "type": "UnknownPackage",
                "name": "amule",
                "version": "3.1.0",
                "purl": "pkg:generic/amule@3.1.0",
            },
            {
                "type": "deb",
                "name": "amule",
                "version": "1:2.3.3-3",
                "purl": "pkg:deb/debian/amule@1:2.3.3-3",
            },
            {"type": "python", "name": "packaging", "version": "24.0"},
        ],
    )
    assert SyftSbomReader().read_declared_components(path) == [
        DeclaredComponent(name="amule", version="3.1.0")
    ]


@_READS
def test_reading_an_absent_sbom_raises_a_broken_input_naming_it(
    *, read: _SbomRead, tmp_path: Path
) -> None:
    sbom_path = tmp_path / "absent.syft.json"

    with pytest.raises(BrokenInputError, match=f"^{re.escape(str(sbom_path))}: no such file$"):
        _read(read, sbom_path=sbom_path)


@_READS
def test_reading_a_directory_raises_a_broken_input_naming_it(
    *, read: _SbomRead, tmp_path: Path
) -> None:
    with pytest.raises(BrokenInputError, match=f"^{re.escape(str(tmp_path))}: Is a directory$"):
        _read(read, sbom_path=tmp_path)


@_READS
def test_reading_an_sbom_not_in_utf_8_raises_a_broken_input_naming_it(
    *, read: _SbomRead, tmp_path: Path
) -> None:
    sbom_path = tmp_path / "sbom.syft.json"
    sbom_path.write_bytes(b'{"artifacts": "\xe9"}')

    with pytest.raises(BrokenInputError, match=f"^{re.escape(str(sbom_path))}: not UTF-8$"):
        _read(read, sbom_path=sbom_path)


@_READS
def test_reading_an_sbom_not_in_json_raises_a_broken_input_naming_it(
    *, read: _SbomRead, tmp_path: Path
) -> None:
    sbom_path = tmp_path / "sbom.syft.json"
    sbom_path.write_text("{")

    with pytest.raises(BrokenInputError, match=f"^{re.escape(str(sbom_path))}: not JSON$"):
        _read(read, sbom_path=sbom_path)


@_READS
@pytest.mark.parametrize(
    "document",
    [
        {},
        {"artifacts": 3},
        {"artifacts": ["amule"]},
        {"artifacts": [{"type": "deb", "name": "zlib1g"}]},
        {"artifacts": [{"type": "deb", "name": "zlib1g", "version": "1", "purl": 3}]},
    ],
    ids=["no-artifacts", "artifacts-not-a-list", "artifact-not-an-object", "no-version", "purl"],
)
def test_reading_a_json_not_a_syft_sbom_raises_a_broken_input_naming_it(
    *, read: _SbomRead, document: object, tmp_path: Path
) -> None:
    sbom_path = tmp_path / "sbom.syft.json"
    sbom_path.write_text(json.dumps(document))

    with pytest.raises(
        BrokenInputError, match=f"^{re.escape(str(sbom_path))}: not a Syft JSON SBOM$"
    ):
        _read(read, sbom_path=sbom_path)
