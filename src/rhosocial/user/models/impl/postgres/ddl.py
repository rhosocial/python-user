# src/rhosocial/user/models/impl/postgres/ddl.py
"""Translate this library's declarations into the selected backend's DDL.

This module is the library's own, application-level translation. A model
declares field facts with annotations (``UseSqlType``, ``UseConstraint``,
``UseIndex``, ``UseComment``, ``UseColumnAttributes``, ``UseFieldGenerator``)
and its foreign keys with ``__foreign_keys__``.  Those declarations are read
through the framework's *declaration* surface (``ModelDDLDeclaration``
accessors such as ``ddl_field_names()`` and ``column_data_type()``), which is
dialect-free, and are turned into the typed statement nodes of the backend that
will render them: ``CreateTableStatement``, ``CreateIndexStatement``,
``CommentOnStatement``, ``DropTableStatement`` and ``AlterTableStatement``.

Every statement here is bound to the dialect passed in and is rendered by that
backend's own formatter; capability questions ("may indexes be inlined?") are
asked of the dialect.  There is no cross-backend policy in this module and
nothing here executes SQL.

The statements are published as the named queries of
:mod:`rhosocial.user.models.impl.postgres.schema`, which is the surface a backend CLI or a
test applies.  :class:`ModelDDL` is the builder those queries call.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple, Type

from rhosocial.activerecord.backend.dialect.exceptions import (
    UnsupportedDataTypeError,
    UnsupportedFeatureError,
)
from rhosocial.activerecord.backend.expression.objects import Index, Table
from rhosocial.activerecord.backend.expression.statements import (
    AddTableConstraintAction,
    AlterTableStatement,
    CharacterSetClause,
    CollationClause,
    ColumnCommentClause,
    ColumnConstraint,
    ColumnDefinition,
    ColumnForeignKeyConstraint,
    CommentObjectType,
    CommentOnStatement,
    CreateIndexStatement,
    CreateTableStatement,
    DropTableStatement,
    ForeignKeyConstraint,
    IndexDefinition,
    ReferentialAction,
    TableConstraint,
)
from rhosocial.activerecord.backend.expression.types import DataType
from rhosocial.activerecord.backend.suggestion.definitions import (
    GeneratedKeyGeneration,
    GeneratedKeyOptions,
    GeneratedKeyRequest,
)
from rhosocial.activerecord.backend.suggestion.protocols import (
    GeneratedKeySuggestionSupport,
)
from rhosocial.activerecord.base import (
    CharacterSetAttribute,
    CollationAttribute,
    ColumnOptions,
    IdentityAttribute,
    UseFieldGenerator,
    UseSqlType,
)
from rhosocial.activerecord.base.annotation_lookup import (
    describe_annotation,
    strip_annotation,
    table_entry_for,
)

__all__ = [
    "DeclaredForeignKey",
    "ForeignKeyCatalog",
    "FOREIGN_KEY_ACTIONS",
    "ModelDDL",
]

#: Referential actions a ``__foreign_keys__`` declaration may name.
FOREIGN_KEY_ACTIONS = {
    "cascade": ReferentialAction.CASCADE,
    "restrict": ReferentialAction.RESTRICT,
    "set null": ReferentialAction.SET_NULL,
    "no action": ReferentialAction.NO_ACTION,
}


@dataclass(frozen=True)
class DeclaredForeignKey:
    """One validated ``__foreign_keys__`` entry."""

    column: str
    referenced_table: str
    referenced_column: str
    action: str

    def shape(self) -> Tuple[Tuple[str, ...], str, Tuple[str, ...]]:
        """``(columns, referenced_table, referenced_columns)`` -- matching key."""
        return ((self.column,), self.referenced_table, (self.referenced_column,))


class ForeignKeyCatalog:
    """The ``__foreign_keys__`` declarations of a model set, validated.

    Shape: ``{column: (target_table, target_column, action)}``.  A typo would
    otherwise reach the DDL as a silently wrong constraint, so it fails here
    instead.
    """

    @classmethod
    def specs(cls, model: Type[Any]) -> Dict[str, DeclaredForeignKey]:
        """The declared foreign keys of *model*, with the column as the key."""
        declared = getattr(model, "__foreign_keys__", None) or {}
        specs: Dict[str, DeclaredForeignKey] = {}
        for column, value in declared.items():
            try:
                table, target, action = value
            except (TypeError, ValueError) as exc:
                raise TypeError(
                    f"{model.__name__}.__foreign_keys__[{column!r}] must be "
                    f"(table, column, action)"
                ) from exc
            normalized = str(action).lower()
            if normalized not in FOREIGN_KEY_ACTIONS:
                raise ValueError(
                    f"{model.__name__}.__foreign_keys__[{column!r}] has unknown "
                    f"action {action!r}; use one of {sorted(FOREIGN_KEY_ACTIONS)}"
                )
            specs[str(column)] = DeclaredForeignKey(
                column=str(column),
                referenced_table=str(table),
                referenced_column=str(target),
                action=normalized,
            )
        return specs

    @classmethod
    def present(cls, backend: Any, models: Iterable[Type[Any]]) -> Dict[str, Any]:
        """``{table: {(columns, referenced_table, referenced_columns)}}`` on *backend*."""
        introspector = getattr(backend, "introspector", None)
        if introspector is None:
            return {}
        present: Dict[str, Any] = {}
        for model in models:
            table = model.table_name()
            rows = introspector.list_foreign_keys(table) or ()
            present[table] = {
                (tuple(row.columns), row.referenced_table, tuple(row.referenced_columns))
                for row in rows
            }
        return present

    @classmethod
    async def present_async(cls, backend: Any, models: Iterable[Type[Any]]) -> Dict[str, Any]:
        """Asynchronous counterpart of :meth:`present`."""
        introspector = getattr(backend, "introspector", None)
        if introspector is None:
            return {}
        present: Dict[str, Any] = {}
        for model in models:
            table = model.table_name()
            rows = await introspector.list_foreign_keys(table) or ()
            present[table] = {
                (tuple(row.columns), row.referenced_table, tuple(row.referenced_columns))
                for row in rows
            }
        return present

    @classmethod
    def alter_statements(
        cls,
        backend: Any,
        models: Iterable[Type[Any]],
        existing: Dict[str, Any],
    ) -> List[AlterTableStatement]:
        """``ALTER TABLE ... ADD CONSTRAINT`` for declared FKs not yet present.

        ``existing`` maps a table name to the set of
        ``(columns, referenced_table, referenced_columns)`` it already has.
        Matching on the referenced shape rather than on a name means a table
        built with inline constraints is not altered a second time.

        This repair is deliberately programmatic rather than a named query: it
        only adds what introspection says is missing, which no static statement
        can express.
        """
        dialect = backend.dialect
        statements: List[AlterTableStatement] = []
        for model in models:
            source = ModelDDL(model)
            present = existing.get(source.table_name(), set())
            for spec in cls.specs(model).values():
                if spec.shape() in present:
                    continue
                constraint = ForeignKeyConstraint(
                    dialect,
                    columns=[spec.column],
                    foreign_key_table=source.table_reference(dialect, spec.referenced_table),
                    foreign_key_columns=[spec.referenced_column],
                    on_delete=FOREIGN_KEY_ACTIONS[spec.action],
                    name=f"fk_{source.table_name()}_{spec.column}",
                )
                statements.append(
                    AlterTableStatement(
                        table=source.table_reference(dialect),
                        actions=[AddTableConstraintAction(dialect, constraint)],
                    )
                )
        return statements


class ModelDDL:
    """One model's declarations, rendered as a dialect's typed statements.

    The class reads the declaration surface only; it never inspects a live
    database and never renders SQL itself.  Construct it per statement: the
    declaration belongs to the model, the dialect belongs to the call.

    ``schema`` forces the schema that qualifies this model's object
    references, overriding whatever the model or the configured backend
    resolves.  Passing ``None`` (the default) keeps that resolution untouched,
    so an existing caller renders exactly what it rendered before.
    """

    def __init__(self, model: Type[Any], *, schema: Optional[str] = None) -> None:
        self.model = model
        self._schema = schema

    # -- object references -------------------------------------------------

    def table_name(self) -> str:
        return self.model.table_name()

    def schema_name(self) -> Optional[str]:
        """The schema that qualifies this model's object references.

        A schema named at construction wins.  Otherwise it is resolved by the
        model itself (its own declaration, then the configured backend's
        default schema), so a connection-level default reaches the DDL exactly
        as it reaches queries.  ``None`` keeps names unqualified.
        """
        if self._schema is not None:
            return self._schema
        resolver = getattr(self.model, "effective_schema_name", None)
        if callable(resolver):
            return resolver()
        declared = getattr(self.model, "schema_name", None)
        return declared() if callable(declared) else None

    def table_reference(self, dialect: Any, name: Optional[str] = None) -> Table:
        """A ``Table`` node qualified the way this model's references are."""
        return Table(
            dialect,
            self.table_name() if name is None else name,
            schema_name=self.schema_name(),
        )

    # -- field facts -------------------------------------------------------

    def fields(self) -> Tuple[str, ...]:
        """Fields that take part in DDL, in declaration order."""
        names = getattr(self.model, "ddl_field_names", None)
        if callable(names):
            return tuple(names())
        return tuple(self.model.model_fields)

    def column_name(self, field: str) -> str:
        namer = getattr(self.model, "column_name", None)
        return namer(field) if callable(namer) else field

    def python_type(self, field: str) -> Any:
        return self.model.field_python_type(field)

    def is_optional(self, field: str) -> bool:
        return bool(self.model.field_is_optional(field))

    def column_constraints(self, field: str) -> Sequence[ColumnConstraint]:
        return tuple(self.model.column_constraints(field))

    def column_attributes(self, field: str) -> Sequence[Any]:
        return tuple(self.model.column_attributes(field))

    def column_annotations(self, field: str) -> Tuple[Any, ...]:
        reader = getattr(self.model, "column_annotations", None)
        if callable(reader):
            return tuple(reader(field))
        return ()

    def column_comment(self, field: str) -> Optional[str]:
        return self.model.column_comment(field)

    def generated_column(self, field: str) -> Optional[Any]:
        return self.model.generated_column(field)

    def column_options(self, field: str) -> Tuple[ColumnOptions, ...]:
        options = self.model.column_options(field)
        if options is None:
            return ()
        if isinstance(options, ColumnOptions):
            return (options,)
        return tuple(options)

    def table_constraints(self) -> Sequence[TableConstraint]:
        return tuple(self.model.table_constraints())

    def indexes(self) -> Tuple[IndexDefinition, ...]:
        """Every declared index, deduplicated by name (table-level wins)."""
        getter = getattr(self.model, "ddl_indexes", None)
        if callable(getter):
            return tuple(getter())
        indexes = tuple(self.model.table_indexes())
        return indexes

    # -- capabilities asked of the dialect ---------------------------------

    def inlines_indexes(self, dialect: Any) -> bool:
        return bool(dialect.supports_inline_index())

    def inlines_comments(self, dialect: Any) -> bool:
        return bool(dialect.supports_column_comment())

    def supports_if_exists(self, dialect: Any) -> bool:
        return bool(dialect.supports_if_exists_table())

    # -- data types --------------------------------------------------------

    def resolve_data_type(self, field: str, dialect: Any) -> DataType:
        """The first declared candidate this dialect renders, else its own."""
        candidates = self._declared_types(field)
        if not candidates:
            return self._suggested_data_type(field, dialect)
        refusals: List[str] = []
        for candidate in candidates:
            bound = self._bind_type(candidate, dialect)
            try:
                bound.to_sql()
            except (UnsupportedDataTypeError, UnsupportedFeatureError) as error:
                refusals.append(f"{candidate!r}: {error}")
                continue
            return bound
        detail = "\n".join(f"  - {refusal}" for refusal in refusals)
        raise ValueError(
            f"{self.table_name()}.{field}: no declared type is supported by "
            f"{type(dialect).__name__}. Each candidate was refused:\n{detail}\n"
            f"Declare a type this backend renders (UseSqlType(...))."
        )

    def _declared_types(self, field: str) -> Tuple[DataType, ...]:
        declared = self.model.column_data_type(field)
        if declared is None:
            return ()
        if isinstance(declared, UseSqlType):
            return tuple(declared.data_types)
        if isinstance(declared, DataType):
            return (declared,)
        return tuple(declared)

    @staticmethod
    def _bind_type(data_type: DataType, dialect: Any) -> DataType:
        """Bind a declared type on a copy, keeping the model's own value intact."""
        bound = copy.copy(data_type)
        bound.dialect = dialect
        return bound

    def _suggested_data_type(self, field: str, dialect: Any) -> DataType:
        """The dialect's own storage declaration for a field that declares none."""
        python_type = strip_annotation(self.python_type(field))
        answer = dialect.suggest_data_types()
        entry = table_entry_for(python_type, answer.table)
        suggested = answer.table[entry].value if entry is not None else None
        reason = answer.table[entry].reason if entry is not None else ""
        if suggested is None:
            extras = dialect.suggest_specific_data_types().table
            extra = extras.get(python_type)
            suggested = extra.value if extra is not None else None
            reason = reason or (extra.reason if extra is not None else "")
        if suggested is None:
            raise ValueError(
                f"{self.table_name()}.{field} declares no SQL type, and "
                f"{type(dialect).__name__} suggests none for "
                f"{describe_annotation(self.python_type(field))}. Declare the "
                f"field with UseSqlType(...)."
                + (f" The dialect's reason: {reason}" if reason else "")
            )
        bound = self._bind_type(suggested, dialect)
        try:
            bound.to_sql()
        except (UnsupportedDataTypeError, UnsupportedFeatureError) as error:
            raise ValueError(
                f"{self.table_name()}.{field}: {type(dialect).__name__} suggests "
                f"{suggested!r} for {describe_annotation(self.python_type(field))}, "
                f"but cannot render it ({error}). Declare the field with "
                f"UseSqlType(...)."
            ) from error
        return bound

    # -- generated keys ----------------------------------------------------

    def has_identity(self, field: str) -> bool:
        """Whether the database generates this column's value.

        Two routes: an explicit ``IdentityAttribute`` declaration, or the
        declaration of the write path itself -- a single-column primary key of
        Python type ``int`` the caller is not required to supply.  A field with
        a value-generation annotation is Python's to fill, so it is not an
        identity column.
        """
        return self.declares_identity(field) or self._infers_identity(field)

    def declares_identity(self, field: str) -> bool:
        return any(
            isinstance(attribute, IdentityAttribute) for attribute in self.column_attributes(field)
        )

    def _infers_identity(self, field: str) -> bool:
        if self.declares_identity(field):
            return False
        if self.model.is_composite_pk():
            return False
        if tuple(self.model.primary_key_columns()) != (self.column_name(field),):
            return False
        if not self.is_optional(field) or self.python_type(field) is not int:
            return False
        return not any(
            isinstance(annotation, UseFieldGenerator)
            for annotation in self.column_annotations(field)
        )

    def generated_key(self, field: str, dialect: Any, data_type: DataType) -> Tuple[DataType, Any]:
        """``(storage type, attribute clause)`` for a database-generated key."""
        declared = self.declares_identity(field)
        inferred = self._infers_identity(field)
        if not (declared or inferred):
            return data_type, None
        if not isinstance(dialect, GeneratedKeySuggestionSupport):
            if declared:
                raise ValueError(
                    f"{self.table_name()}.{field} is explicitly declared as a "
                    f"database-generated key, but {type(dialect).__name__} implements "
                    f"no generated-key suggestion. Cancel the marker or declare the "
                    f"mechanism explicitly."
                )
            return data_type, None
        answer = dialect.suggest_generated_key(
            GeneratedKeyRequest(
                default_type=data_type,
                options=self._generated_key_options(field),
                declared=declared,
                namespace=self.schema_name(),
                owner=f"{self.table_name()}.{self.column_name(field)}",
            )
        )
        if answer.actionable:
            return answer.storage_type or data_type, answer.clause
        if declared:
            raise ValueError(
                f"{self.table_name()}.{field} is explicitly declared as a "
                f"database-generated key, but {type(dialect).__name__} reports "
                f"'{answer.action.value}'. Cancel the marker or declare the "
                f"mechanism explicitly."
            )
        return data_type, None

    def _generated_key_options(self, field: str) -> GeneratedKeyOptions:
        for attribute in self.column_attributes(field):
            if isinstance(attribute, IdentityAttribute):
                return GeneratedKeyOptions(
                    generation=GeneratedKeyGeneration(attribute.generation),
                    start=attribute.start,
                    increment=attribute.increment,
                    minvalue=attribute.minvalue,
                    maxvalue=attribute.maxvalue,
                    cycle=attribute.cycle,
                )
        return GeneratedKeyOptions()

    # -- columns -----------------------------------------------------------

    def columns(
        self, dialect: Any, *, include_comments: bool = False
    ) -> Tuple[ColumnDefinition, ...]:
        """The typed column definitions of this model on *dialect*."""
        columns: List[ColumnDefinition] = []
        for field in self.fields():
            data_type = self.resolve_data_type(field, dialect)
            data_type, generated_key = self.generated_key(field, dialect, data_type)
            attributes = self._translated_attributes(field, dialect)
            if generated_key is not None:
                attributes.append(generated_key)
            comment: Optional[ColumnCommentClause] = None
            if include_comments:
                text = self.column_comment(field)
                if text is not None:
                    comment = ColumnCommentClause(dialect, text)
            generated = self.generated_column(field)
            options = self.column_options(field)
            column_class = self._column_definition_class(field, options)
            column = column_class(
                dialect,
                self.column_name(field),
                data_type,
                constraints=self._column_constraints(field, dialect),
                comment=comment,
                generated_expression=generated(dialect) if generated is not None else None,
                attributes=attributes,
            )
            self._apply_column_options(field, options, column)
            columns.append(column)
        return tuple(columns)

    def _translated_attributes(self, field: str, dialect: Any) -> List[Any]:
        """Expression-layer clauses for this field's declared attributes.

        ``IdentityAttribute`` is a marker: the generated-key suggestion decides
        the mechanism, so it is consumed here rather than rendered.
        """
        translated: List[Any] = []
        for attribute in self.column_attributes(field):
            if isinstance(attribute, IdentityAttribute):
                continue
            if isinstance(attribute, CollationAttribute):
                translated.append(CollationClause(dialect, attribute.name))
            elif isinstance(attribute, CharacterSetAttribute):
                translated.append(CharacterSetClause(dialect, attribute.name))
            else:
                translated.append(attribute)
        return translated

    def _column_constraints(self, field: str, dialect: Any) -> List[ColumnConstraint]:
        """Declared constraints plus this model's inline foreign key."""
        constraints = list(self.column_constraints(field))
        spec = ForeignKeyCatalog.specs(self.model).get(self.column_name(field))
        if spec is not None:
            constraints.append(
                ColumnConstraint(
                    dialect,
                    branch=ColumnForeignKeyConstraint(
                        dialect,
                        references=(
                            self.table_reference(dialect, spec.referenced_table),
                            [spec.referenced_column],
                        ),
                        on_delete=FOREIGN_KEY_ACTIONS[spec.action],
                    ),
                )
            )
        return constraints

    def _column_definition_class(self, field: str, options: Sequence[ColumnOptions]) -> Type[Any]:
        """The column class every declared option on *field* agrees on."""
        classes: List[Type[Any]] = []
        for option in options:
            column_class = option.column_definition_class()
            if column_class not in classes:
                classes.append(column_class)
        if len(classes) > 1:
            names = ", ".join(getattr(item, "__name__", repr(item)) for item in classes)
            raise ValueError(
                f"{self.table_name()}.{field} declares column options that "
                f"require conflicting column definition classes: {names}"
            )
        return classes[0] if classes else ColumnDefinition

    def _apply_column_options(
        self, field: str, options: Sequence[ColumnOptions], column: ColumnDefinition
    ) -> None:
        for option in options:
            if type(option).apply_to is ColumnOptions.apply_to:
                state = getattr(option, "__dict__", None) or {}
                if state or type(column) is not ColumnDefinition:
                    raise TypeError(
                        f"{self.table_name()}.{field}: {type(option).__name__} "
                        f"declares {type(column).__name__} but does not override "
                        f"apply_to(), so its options would be dropped silently"
                    )
            option.apply_to(column)

    # -- indexes and comments ---------------------------------------------

    def index_definitions(self, dialect: Any) -> Tuple[IndexDefinition, ...]:
        """Every declared index, bound to *dialect* for rendering."""
        return tuple(self._bind_index(index, dialect) for index in self.indexes())

    def _bind_index(self, index: IndexDefinition, dialect: Any) -> IndexDefinition:
        bound = copy.copy(index)
        bound.dialect = dialect
        where = bound.partial_condition
        if callable(where) and not hasattr(where, "to_sql"):
            where = where(dialect)
        if hasattr(where, "to_sql"):
            bound.partial_condition = where
            where.dialect = dialect
        return bound

    def create_indexes(
        self, dialect: Any, *, if_not_exists: Optional[bool] = None
    ) -> Tuple[CreateIndexStatement, ...]:
        """Standalone ``CREATE INDEX`` statements for every declared index.

        ``if_not_exists`` overrides the flag the declaration itself carries
        for this call; ``None`` (the default) keeps it, so an existing caller
        renders exactly what it rendered before.  A provisioning plan that is
        re-applied passes ``True`` and does not have to flip the model's
        marker.
        """
        table = self.table_reference(dialect)
        statements: List[CreateIndexStatement] = []
        for index in self.index_definitions(dialect):
            statements.append(
                CreateIndexStatement(
                    dialect,
                    index=Index(dialect, index.name),
                    table=table,
                    columns=index.columns,
                    unique=index.unique,
                    if_not_exists=(
                        index.if_not_exists if if_not_exists is None else if_not_exists
                    ),
                    index_type=index.type,
                    where=index.partial_condition,
                    include=index.include_columns,
                    tablespace=index.tablespace,
                    concurrent=bool(index.concurrent),
                )
            )
        return tuple(statements)

    def comments(self, dialect: Any) -> Tuple[CommentOnStatement, ...]:
        """Standalone ``COMMENT ON COLUMN`` statements for declared comments."""
        table = self.table_reference(dialect)
        statements: List[CommentOnStatement] = []
        for field in self.fields():
            text = self.column_comment(field)
            if text is None:
                continue
            statements.append(
                CommentOnStatement(
                    dialect,
                    CommentObjectType.COLUMN,
                    table,
                    comment=text,
                    column=self.column_name(field),
                )
            )
        return tuple(statements)

    # -- statements --------------------------------------------------------

    def create_table(
        self,
        dialect: Any,
        *,
        if_not_exists: bool = False,
        include_indexes: Optional[bool] = None,
        include_comments: Optional[bool] = None,
    ) -> CreateTableStatement:
        """The ``CREATE TABLE`` expression for this model on *dialect*.

        ``include_indexes`` / ``include_comments`` default to the dialect's own
        capability answer; passing a value is an explicit decision by the
        caller (a caller that will emit those statements separately).
        """
        inlines_indexes = (
            self.inlines_indexes(dialect) if include_indexes is None else include_indexes
        )
        inlines_comments = (
            self.inlines_comments(dialect) if include_comments is None else include_comments
        )
        return CreateTableStatement(
            dialect=dialect,
            table=self.table_reference(dialect),
            columns=list(self.columns(dialect, include_comments=inlines_comments)),
            indexes=list(self.index_definitions(dialect)) if inlines_indexes else [],
            table_constraints=list(self.table_constraints()),
            table_options=self._table_options(dialect, include_comments=inlines_comments),
            storage_options=self.model.table_storage_options(),
            partition=self._table_partition(dialect),
            tablespace=self.model.table_tablespace(),
            inherits=self.model.table_inherits(),
            if_not_exists=if_not_exists,
        )

    def _table_options(self, dialect: Any, *, include_comments: bool) -> Any:
        options = self.model.table_options()
        if options is None:
            return None
        options.dialect = dialect
        if not include_comments and getattr(options, "comment", None) is not None:
            options = copy.copy(options)
            options.dialect = dialect
            options.comment = None
        return options

    def _table_partition(self, dialect: Any) -> Any:
        partition = self.model.table_partition()
        if partition is None:
            return None
        partition.dialect = dialect
        return partition

    def drop_table(self, dialect: Any, *, if_exists: Optional[bool] = None) -> DropTableStatement:
        """The ``DROP TABLE`` expression for this model on *dialect*."""
        resolved = self.supports_if_exists(dialect) if if_exists is None else if_exists
        return DropTableStatement(
            dialect,
            self.table_reference(dialect),
            if_exists=resolved,
        )
