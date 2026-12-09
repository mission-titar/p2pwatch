from p2pwatch.adapters.driving.webui.view_models import (
    DbOptionViewModel,
    QueryAnswerViewModel,
    QueryRowViewModel,
)


def test_query_row_holds_cells() -> None:
    assert QueryRowViewModel(cells=("a", "b")).cells == ("a", "b")


def test_query_answer_view_model_holds_fields() -> None:
    query_answer_view_model = QueryAnswerViewModel(
        columns=("x",),
        rows=(QueryRowViewModel(cells=("1",)),),
        row_count=1,
        elapsed_ms=3,
        truncated=(),
    )
    assert query_answer_view_model.columns == ("x",)
    assert query_answer_view_model.row_count == 1
    assert query_answer_view_model.truncated == ()


def test_db_option_precomputes_selected_attr() -> None:
    assert DbOptionViewModel(
        value="catalog", label="catalog.db", selected_attr="selected"
    ).selected_attr == ("selected")
