"""``matcher.yml`` as written, read by pydantic, and the matcher config it builds."""

from pathlib import PurePath
from typing import Annotated, Any, Literal, NoReturn

from pydantic import (
    AfterValidator,
    BeforeValidator,
    Discriminator,
    Field,
    GetPydanticSchema,
    Tag,
    ValidationError,
    create_model,
)
from pydantic_core import PydanticCustomError

from p2pwatch.adapters.driven.config.validation_problems import (
    TAG_MARK,
    StrictSchema,
    refuse_control_character,
    renamed_key,
    validation_problems,
)
from p2pwatch.domain.invalid_config import InvalidConfigError
from p2pwatch.domain.matching.config import (
    DEFAULT_MIN_SIMILARITY,
    DEFAULT_REGEX_FLAGS,
    AllDefinition,
    AnyDefinition,
    AttributeBetweenDefinition,
    ConditionDefinition,
    ConditionExpression,
    ConditionReference,
    CoverageDefinition,
    KeywordDefinition,
    MatcherConfig,
    NotDefinition,
    Operand,
    RegexDefinition,
    Rule,
    Scope,
)
from p2pwatch.domain.matching.decision_tier import DecisionTier
from p2pwatch.domain.matching.validation import (
    cross_value_problems,
    expand_fragments,
)

_FILE_NAME = "matcher.yml"


def _refuse_segment_placeholder(pattern: str) -> str:
    if "{segment}" in pattern:
        raise PydanticCustomError(
            "config_value_renamed",
            f"placeholder '{{segment}}' was renamed '{{letter}}', rename it in {_FILE_NAME}",
        )
    return pattern


_Pattern = Annotated[str, AfterValidator(_refuse_segment_placeholder)]
_Fraction = Annotated[float, Field(ge=0, le=1)]


class _KeywordSchema(StrictSchema):
    keyword: str


class _RegexSchema(StrictSchema):
    regex: _Pattern
    flags: str = DEFAULT_REGEX_FLAGS


class _CoverageKeysSchema(StrictSchema):
    coverage: str
    min_coverage: _Fraction
    min_similarity: _Fraction = DEFAULT_MIN_SIMILARITY


class _ConditionReferenceKeysSchema(StrictSchema):
    condition: str
    min_coverage: _Fraction | None = None
    min_similarity: _Fraction | None = None


# Every refusing field is built, since vulture reads a field nothing reads as dead code.
_COVERAGE_RENAMED: dict[str, Any] = {
    "min": (renamed_key("min_coverage", file_name=_FILE_NAME), None),
    "fuzz": (renamed_key("min_similarity", file_name=_FILE_NAME), None),
}
_CoverageSchema = create_model("_CoverageSchema", __base__=_CoverageKeysSchema, **_COVERAGE_RENAMED)
_REFERENCE_RENAMED: dict[str, Any] = _COVERAGE_RENAMED | {
    "token": (renamed_key("condition", file_name=_FILE_NAME), None)
}
_ConditionReferenceSchema = create_model(
    "_ConditionReferenceSchema", __base__=_ConditionReferenceKeysSchema, **_REFERENCE_RENAMED
)
# mypy reads the keys' class, which a built schema extends: pydantic validates by the schema.
_AS_COVERAGE_SCHEMA = GetPydanticSchema(lambda _source, handler: handler(_CoverageSchema))
_AS_REFERENCE_SCHEMA = GetPydanticSchema(
    lambda _source, handler: handler(_ConditionReferenceSchema)
)

_RENAMED_ATTRIBUTES = {"size_mb": "size_mib", "duration_sec": "duration_seconds"}


def _refuse_renamed_attribute(attribute: object) -> object:
    if isinstance(attribute, str) and attribute in _RENAMED_ATTRIBUTES:
        raise PydanticCustomError(
            "config_value_renamed",
            f"'{attribute}' was renamed '{_RENAMED_ATTRIBUTES[attribute]}', "
            f"rename it in {_FILE_NAME}",
        )
    return attribute


class _AttributeBetweenSchema(StrictSchema):
    # The engine's READERS_BY_ATTR, which its own tests compare.
    attr_between: Annotated[
        Literal["size_mib", "duration_seconds", "bitrate_kbps"],
        BeforeValidator(_refuse_renamed_attribute),
    ]
    min: float | None = None
    max: float | None = None


def _refuse_an_empty_range(condition: _AttributeBetweenSchema) -> _AttributeBetweenSchema:
    if condition.min is not None and condition.max is not None and condition.min > condition.max:
        raise PydanticCustomError("empty_range", "'min' is above 'max', an empty range")
    return condition


_EXPRESSION_KEYS = ("all", "any", "not")
_LEAF_KEYS = ("keyword", "regex", "coverage", "attr_between")
_NO_SHAPE = f"{TAG_MARK}no_shape"


def _condition_shape(condition: object) -> str | None:
    """The tag of ``condition``'s shape: a condition expression first, as 4.x read it, then its
    one leaf key; ``_NO_SHAPE`` for none or two, ``None`` for no mapping."""
    if not isinstance(condition, dict):
        return None
    if expression := _expression_shape(condition):
        return expression
    leaf_keys = [key for key in _LEAF_KEYS if key in condition]
    return f"{TAG_MARK}{leaf_keys[0]}" if len(leaf_keys) == 1 else _NO_SHAPE


def _refuse_the_shape(condition: dict[Any, Any]) -> NoReturn:
    # The discriminator cannot raise: its error would drop every other problem of the document.
    if leaf_keys := sorted(key for key in _LEAF_KEYS if key in condition):
        raise PydanticCustomError(
            "condition_shape",
            "a leaf condition has exactly one type-key, got {keys}",
            {"keys": leaf_keys},
        )
    raise PydanticCustomError(
        "condition_shape",
        "unknown condition shape: keys {keys}",
        {"keys": sorted(str(key) for key in condition)},
    )


_ALL = f"{TAG_MARK}all"
_ANY = f"{TAG_MARK}any"
_NOT = f"{TAG_MARK}not"
_NAME = f"{TAG_MARK}name"
_REFERENCE = f"{TAG_MARK}reference"
_NOT_ONE_EXPRESSION = f"{TAG_MARK}not_one_expression"


def _expression_shape(mapping: dict[Any, Any]) -> str | None:
    """The tag of ``mapping``'s condition expression key, ``_NOT_ONE_EXPRESSION`` for two, ``None``
    for none."""
    present = [key for key in _EXPRESSION_KEYS if key in mapping]
    if not present:
        return None
    return f"{TAG_MARK}{present[0]}" if len(present) == 1 else _NOT_ONE_EXPRESSION


def _rule_shape(rule: object) -> str | None:
    if not isinstance(rule, dict):
        return None
    return _expression_shape(rule) or _NOT_ONE_EXPRESSION


def _operand_shape(operand: object) -> str | None:
    """A condition name, a condition expression, else a ``{condition: ...}`` reference; ``None``
    for no string and no mapping."""
    if isinstance(operand, str):
        return _NAME
    if not isinstance(operand, dict):
        return None
    return _expression_shape(operand) or _REFERENCE


def _refuse_the_expressions(mapping: dict[Any, Any]) -> NoReturn:
    raise PydanticCustomError(
        "expression_shape",
        "exactly one condition expression (all/any/not) expected, got {keys}",
        {"keys": [key for key in _EXPRESSION_KEYS if key in mapping]},
    )


# Any, since its validator refuses every value: pydantic has no schema for Never.
_NotOneExpressionSchema = Annotated[
    Any, BeforeValidator(_refuse_the_expressions), Tag(_NOT_ONE_EXPRESSION)
]


# Lazy, so that the condition expressions below can hold it.
type _OperandSchema = Annotated[
    Annotated[str, Tag(_NAME)]
    | Annotated[_ConditionReferenceKeysSchema, _AS_REFERENCE_SCHEMA, Tag(_REFERENCE)]
    | Annotated[_AllSchema, Tag(_ALL)]
    | Annotated[_AnySchema, Tag(_ANY)]
    | Annotated[_NotSchema, Tag(_NOT)]
    | _NotOneExpressionSchema,
    Discriminator(
        _operand_shape,
        custom_error_type="operand_type",
        custom_error_message="Input should be a valid string or dictionary",
    ),
]


class _AllSchema(StrictSchema):
    operands: list[_OperandSchema] = Field(alias="all", min_length=1)


class _AnySchema(StrictSchema):
    operands: list[_OperandSchema] = Field(alias="any", min_length=1)


class _NotSchema(StrictSchema):
    operand: _OperandSchema = Field(alias="not")


class _RuleKeysSchema(StrictSchema):
    name: Annotated[str, Field(min_length=1), AfterValidator(refuse_control_character)]
    # DecisionTier's values, which its own tests compare: strict, pydantic refuses a str for it.
    tier: Literal["catalog", "notify", "download"]
    scope: Scope


class _AllRuleSchema(_AllSchema, _RuleKeysSchema):
    """A rule whose condition expression is ``all``."""


class _AnyRuleSchema(_AnySchema, _RuleKeysSchema):
    """A rule whose condition expression is ``any``."""


class _NotRuleSchema(_NotSchema, _RuleKeysSchema):
    """A rule whose condition expression is ``not``."""


type _RuleSchema = Annotated[
    Annotated[_AllRuleSchema, Tag(_ALL)]
    | Annotated[_AnyRuleSchema, Tag(_ANY)]
    | Annotated[_NotRuleSchema, Tag(_NOT)]
    | _NotOneExpressionSchema,
    Discriminator(
        _rule_shape,
        custom_error_type="rule_type",
        custom_error_message="Input should be a valid dictionary",
    ),
]


type _ConditionSchema = Annotated[
    Annotated[_KeywordSchema, Tag(f"{TAG_MARK}keyword")]
    | Annotated[_RegexSchema, Tag(f"{TAG_MARK}regex")]
    | Annotated[_CoverageKeysSchema, _AS_COVERAGE_SCHEMA, Tag(f"{TAG_MARK}coverage")]
    | Annotated[
        _AttributeBetweenSchema,
        AfterValidator(_refuse_an_empty_range),
        Tag(f"{TAG_MARK}attr_between"),
    ]
    | Annotated[_AllSchema, Tag(_ALL)]
    | Annotated[_AnySchema, Tag(_ANY)]
    | Annotated[_NotSchema, Tag(_NOT)]
    | _NotOneExpressionSchema
    | Annotated[Any, BeforeValidator(_refuse_the_shape), Tag(_NO_SHAPE)],
    Discriminator(
        _condition_shape,
        custom_error_type="condition_type",
        custom_error_message="Input should be a valid dictionary",
    ),
]


class _RootKeysSchema(StrictSchema):
    fragments: dict[str, _Pattern] = Field(default_factory=dict)
    conditions: dict[str, _ConditionSchema] = Field(default_factory=dict)
    rules: list[_RuleSchema] = Field(default_factory=list)
    vetoes: list[str] = Field(default_factory=list)


_ROOT_RENAMED: dict[str, Any] = {"tokens": (renamed_key("conditions", file_name=_FILE_NAME), None)}
MatcherConfigSchema = create_model("MatcherConfigSchema", __base__=_RootKeysSchema, **_ROOT_RENAMED)


def matcher_config_from_document(document: dict[str, Any], *, file_path: PurePath) -> MatcherConfig:
    """``document``'s matcher config; ``InvalidConfigError`` with every problem of its values,
    or once they hold, every problem across them."""
    try:
        schema = MatcherConfigSchema.model_validate(document)
    except ValidationError as error:
        raise InvalidConfigError(
            validation_problems(error, document=document, file_path=file_path)
        ) from None
    matcher_config = MatcherConfig(
        conditions={
            name: _condition_definition(condition, fragments=schema.fragments)
            for name, condition in schema.conditions.items()
        },
        rules=tuple(_rule(rule) for rule in schema.rules),
        vetoes=tuple(schema.vetoes),
    )
    if rule_problems := cross_value_problems(
        matcher_config, fragments=schema.fragments, file_path=file_path
    ):
        raise InvalidConfigError(rule_problems)
    return matcher_config


def _condition_definition(
    condition: _ConditionSchema, *, fragments: dict[str, str]
) -> ConditionDefinition:
    match condition:
        case _KeywordSchema():
            return KeywordDefinition(phrase=condition.keyword)
        case _RegexSchema():
            pattern = expand_fragments(condition.regex, fragments=fragments)
            return RegexDefinition(pattern=pattern, flags=condition.flags)
        case _CoverageKeysSchema():
            return CoverageDefinition(
                reference=condition.coverage,
                min_coverage=condition.min_coverage,
                min_similarity=condition.min_similarity,
            )
        case _AttributeBetweenSchema():
            return AttributeBetweenDefinition(
                attr=condition.attr_between, min_bound=condition.min, max_bound=condition.max
            )
        case _:
            return _condition_expression(condition)


def _rule(rule: _RuleSchema) -> Rule:
    return Rule(
        name=rule.name,
        tier=DecisionTier(rule.tier),
        scope=rule.scope,
        expression=_condition_expression(rule),
    )


def _condition_expression(expression: _AllSchema | _AnySchema | _NotSchema) -> ConditionExpression:
    match expression:
        case _AllSchema():
            return AllDefinition(
                operands=tuple(_operand(operand) for operand in expression.operands)
            )
        case _AnySchema():
            return AnyDefinition(
                operands=tuple(_operand(operand) for operand in expression.operands)
            )
        case _:
            return NotDefinition(operand=_operand(expression.operand))


def _operand(operand: _OperandSchema) -> Operand:
    match operand:
        case str():
            return operand
        case _ConditionReferenceKeysSchema():
            return ConditionReference(
                name=operand.condition,
                min_coverage=operand.min_coverage,
                min_similarity=operand.min_similarity,
            )
        case _:
            return _condition_expression(operand)
