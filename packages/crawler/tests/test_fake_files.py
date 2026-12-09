"""Every package's doubles: one per file, named after it, in the circle of what it replaces."""

import ast
from collections import defaultdict
from pathlib import Path

import pytest

from tests.support.port_implementations import (
    PACKAGES_DIR,
    PORTS_CIRCLE,
    ClassDefinition,
    class_def,
    class_definitions,
    implemented_ports,
    package_dir,
    parsed,
    ports,
    shown,
    source_circle,
)
from tests.support.snake_case import snake_case

# A double implementing no port replaces what an adapter or a step receives, or an outside system.
_PORTLESS_CIRCLES = {("adapters", "driven"), ("application", "steps"), ()}
# A double replaces the outermost implementation of its port, the one the code under test is handed.
_CIRCLES_OUTERMOST_FIRST = ("composition", "adapters", "application")


def _is_record(definition: ClassDefinition) -> bool:
    """A dataclass a double returns or keeps, which lives in its double's file."""
    class_node = class_def(definition)
    decorators = [ast.unparse(decorator) for decorator in class_node.decorator_list]
    return not class_node.bases and any(
        decorator.startswith("dataclass") for decorator in decorators
    )


def _is_callback_protocol(class_node: ast.ClassDef) -> bool:
    """A `Protocol` whose only member is `__call__`, which the double receives in its file."""
    bases = [ast.unparse(base) for base in class_node.bases]
    members = [node for node in class_node.body if not isinstance(node, ast.Expr)]
    return bases in (["Protocol"], ["typing.Protocol"]) and [
        isinstance(member, ast.FunctionDef | ast.AsyncFunctionDef) and member.name
        for member in members
    ] == ["__call__"]


def _doubles_by_file() -> dict[Path, list[ClassDefinition]]:
    # A test_*.py beside the doubles tests them and holds none.
    fakes_files = sorted(
        file
        for file in PACKAGES_DIR.glob("*/tests/fakes/**/*.py")
        if file.name != "__init__.py" and not file.name.startswith("test_")
    )
    return {
        file: [
            definition
            for definition in class_definitions(file)
            # A class private to its file, such as a fake's HTTP server, is part of its double.
            if not definition.name.startswith("_")
            and not _is_record(definition)
            and not _is_callback_protocol(class_def(definition))
        ]
        for file in fakes_files
    }


def _source_circles_by_port() -> dict[ClassDefinition, set[tuple[str, ...]]]:
    """The circles of `src` holding a class that implements each port."""
    circles_by_port: dict[ClassDefinition, set[tuple[str, ...]]] = defaultdict(set)
    for file in PACKAGES_DIR.glob("*/src/**/*.py"):
        if source_circle(file) == PORTS_CIRCLE:
            continue
        for definition in class_definitions(file):
            for port in ports(definition):
                circles_by_port[port].add(source_circle(file))
    return circles_by_port


def _outermost(circles: set[tuple[str, ...]]) -> set[tuple[str, ...]]:
    """The outermost of `circles`, none when nothing in `src` implements the port."""
    return (
        {min(circles, key=lambda circle: _CIRCLES_OUTERMOST_FIRST.index(circle[0]))}
        if circles
        else set()
    )


def _writer_reader_pair(reader_name: str) -> list[str]:
    """The sorted names of the pair whose reader is `reader_name`, which one store implements."""
    thing = reader_name.removesuffix("Reader")
    return [f"{thing}Reader", f"{thing}Writer"]


@pytest.mark.parametrize(
    "source",
    [
        "class Runner(Protocol):\n    def __call__(self) -> None: ...",
        "class Loop(Protocol):\n    async def __call__(self) -> None: ...",
        "class Runner(typing.Protocol):\n    def __call__(self) -> None: ...",
    ],
)
def test_a_protocol_whose_only_member_is_call_is_a_callback_protocol(*, source: str) -> None:
    [class_node] = ast.parse(source).body
    assert isinstance(class_node, ast.ClassDef)
    assert _is_callback_protocol(class_node)


@pytest.mark.parametrize(
    "source",
    [
        "class Runner(Protocol):\n    def __call__(self) -> None: ...\n"
        "    def stop(self) -> None: ...",
        "class Runner(Protocol):\n    def run(self) -> None: ...",
        "class Runner(Port):\n    def __call__(self) -> None: ...",
    ],
)
def test_another_class_is_no_callback_protocol(*, source: str) -> None:
    [class_node] = ast.parse(source).body
    assert isinstance(class_node, ast.ClassDef)
    assert not _is_callback_protocol(class_node)


def test_each_fakes_file_holds_one_double_named_after_it() -> None:
    doubles_by_file = _doubles_by_file()
    double_names_by_misnamed_file = {
        str(file.relative_to(PACKAGES_DIR)): [double.name for double in doubles]
        for file, doubles in doubles_by_file.items()
        if [snake_case(double.name) for double in doubles] != [file.stem]
    }
    assert doubles_by_file
    assert double_names_by_misnamed_file == {}


def test_each_double_sits_in_the_circle_of_what_it_replaces() -> None:
    circles_by_port = _source_circles_by_port()
    expected_circles_by_misplaced_double: dict[str, list[str]] = {}
    for file, doubles in _doubles_by_file().items():
        circle = file.parent.relative_to(package_dir(file) / "tests" / "fakes").parts
        for double in doubles:
            double_ports = ports(double)
            expected_circles = (
                _outermost(
                    {port_circle for port in double_ports for port_circle in circles_by_port[port]}
                )
                if double_ports
                else _PORTLESS_CIRCLES
            )
            if circle not in expected_circles:
                expected_circles_by_misplaced_double[shown(double)] = sorted(
                    "/".join(expected_circle) or "." for expected_circle in expected_circles
                )
    assert expected_circles_by_misplaced_double == {}


def test_each_double_implements_one_port_or_one_writer_reader_pair() -> None:
    port_names_by_double = {
        shown(double): sorted(port.name for port in ports(double))
        for doubles in _doubles_by_file().values()
        for double in doubles
    }
    port_names_by_mixing_double = {
        double: port_names
        for double, port_names in port_names_by_double.items()
        if len(port_names) > 1 and port_names != _writer_reader_pair(port_names[0])
    }
    assert {1, 2} <= {len(port_names) for port_names in port_names_by_double.values()}
    assert port_names_by_mixing_double == {}


def test_a_writer_reader_pair_with_doubles_has_one_store() -> None:
    port_sets = [ports(double) for doubles in _doubles_by_file().values() for double in doubles]
    faked_ports = set().union(*port_sets)
    faked_pairs = [
        (writer, reader)
        for writer in faked_ports
        for reader in faked_ports
        if _writer_reader_pair(reader.name) == [reader.name, writer.name]
        and package_dir(writer.file) == package_dir(reader.file)
    ]
    split_pairs = sorted(
        f"{writer.name}, {reader.name}"
        for writer, reader in faked_pairs
        if {writer, reader} not in port_sets
    )
    assert faked_pairs
    assert split_pairs == []


def test_no_class_under_tests_outside_its_fakes_implements_a_port() -> None:
    port_names_by_stray_class = {
        f"{file.relative_to(PACKAGES_DIR)}::{node.name}": sorted(port.name for port in class_ports)
        for file in sorted(PACKAGES_DIR.glob("*/tests/**/*.py"))
        # A test_*.py beside the doubles holds none, so a port's implementation there strays.
        if not file.is_relative_to(package_dir(file) / "tests" / "fakes")
        or file.name.startswith("test_")
        for node in ast.walk(parsed(file))
        if isinstance(node, ast.ClassDef)
        and (class_ports := implemented_ports(file, class_node=node))
    }
    assert port_names_by_stray_class == {}
