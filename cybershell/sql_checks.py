"""Parse SQL offline with an explicit dialect allowlist. Never connect to a database."""

from functools import lru_cache
from hashlib import sha256
from pathlib import Path

from sqlglot import Dialect, ErrorLevel, TokenType, exp
from sqlglot.errors import ParseError, SqlglotError, TokenError

from . import rules

# Use the filename so local audits, masked snapshots, fixes and CI agree.
DIALECTS = {
    "pgsql": "postgres",
    "psql": "postgres",
    "postgres": "postgres",
    "postgresql": "postgres",
    "mysql": "mysql",
    "tsql": "tsql",
    "mssql": "tsql",
    "sqlite": "sqlite",
    "oracle": "oracle",
    "snowflake": "snowflake",
    "bigquery": "bigquery",
    "duckdb": "duckdb",
}
LABELS = {
    "": "SQL",
    "postgres": "PostgreSQL",
    "mysql": "MySQL",
    "tsql": "SQL Server",
    "sqlite": "SQLite",
    "oracle": "Oracle",
    "snowflake": "Snowflake",
    "bigquery": "BigQuery",
    "duckdb": "DuckDB",
}


def dialect(path):
    file = Path(path)
    if file.suffix.lower() == ".sql":
        file = Path(file.stem)
    return DIALECTS.get(file.suffix.lower().lstrip("."), "")


class BatchTokenizer(Dialect.get_or_raise("tsql").tokenizer_class):
    # Preserve tokens following a standalone batch separator. Default TSQL
    # tokenization treats the body after GO as one opaque command string.
    KEYWORDS = {
        **Dialect.get_or_raise("tsql").tokenizer_class.KEYWORDS,
        "GO": TokenType.VAR,
    }


class UnsupportedSQL(ValueError):
    pass


@lru_cache(maxsize=len(LABELS))
def parser_class(name):
    base = Dialect.get_or_raise(name).parser_class

    # The pinned parser normally drops these token positions and logs raw SQL
    # for unsupported commands. Localize both changes to this parser subclass.
    class SourceParser(base):
        PRIMARY_PARSERS = {
            **base.PRIMARY_PARSERS,
            TokenType.NULL: lambda self, token: self.expression(
                exp.Null(), token=token
            ),
        }

        def _parse_update(self):
            token = self._prev
            limit = self._parse_limit(top=True) if name == "tsql" else None
            expr = super()._parse_update().update_positions(token)
            if limit:
                expr.set("limit", limit)
            return expr

        def _parse_delete(self, *args, **kwargs):
            token = self._prev
            limit = self._parse_limit(top=True) if name == "tsql" else None
            expr = super()._parse_delete(*args, **kwargs).update_positions(token)
            if limit:
                expr.set("limit", limit)
            return expr

        def _warn_unsupported(self):
            raise UnsupportedSQL()

    return SourceParser


def outer(node):
    while node.parent and isinstance(node.parent, exp.Paren):
        node = node.parent
    return node.parent


def null_rule(node):
    parent = outer(node)
    if isinstance(parent, (exp.EQ, exp.NEQ)):
        # SET assignments, conflict handlers and SQL Server column aliases
        # also use equality nodes. Only check predicate contexts.
        condition = parent
        while isinstance(condition.parent, (exp.And, exp.Or, exp.Paren, exp.Not)):
            condition = condition.parent
        context = condition.parent
        if isinstance(context, (exp.Where, exp.Having, exp.Join, exp.Qualify)) or (
            isinstance(context, exp.If) and context.this is condition
        ):
            return rules.NULL_COMPARISON
    if isinstance(parent, exp.In) and isinstance(outer(parent), exp.Not):
        if parent.this.unnest() is not node:
            return rules.NULL_LIST
    if isinstance(parent, exp.Distinct) and len(parent.expressions) == 1:
        parent = outer(parent)
    if isinstance(parent, exp.Count) and not parent.expressions:
        return rules.NULL_COUNT


def restricts_target(node, name):
    # Joined target updates may be restricted by ON instead of WHERE.
    # Joining two unrelated tables in a FROM clause does not do this.
    if any(
        j.args.get("on") or j.args.get("using") for j in node.this.args.get("joins", ())
    ):
        return True
    source = node.args.get("from_")
    if name == "tsql" and source and source.this:
        target = node.this.alias_or_name.casefold()
        for join in source.this.args.get("joins", ()):
            predicate = join.args.get("on")
            if (
                predicate
                and target
                and any(
                    c.table.casefold() == target for c in predicate.find_all(exp.Column)
                )
            ):
                return True
    return False


def statement_rule(node, name):
    if isinstance(node, exp.Null):
        return null_rule(node)
    if isinstance(node, (exp.Delete, exp.Update)) and isinstance(node.this, exp.Table):
        if (
            not node.args.get("where")
            and not node.args.get("limit")
            and not restricts_target(node, name)
            and not isinstance(node.parent, exp.When)
        ):
            return rules.UPDATE if isinstance(node, exp.Update) else rules.DELETE


def syntax(add, line):
    add(
        line,
        "SQL syntax error",
        "QA",
        "Medium",
        "The SQL parser could not read this statement.",
        "A query may fail, or this file may need a different SQL dialect.",
        "Check the syntax and dialect. A filename such as report.tsql.sql selects SQL Server.",
    )


def statements(tokens, tsql):
    start = 0
    for index, token in enumerate(tokens):
        batch = (
            tsql
            and token.token_type == TokenType.VAR
            and token.text.upper() == "GO"
            and (not index or tokens[index - 1].line != token.line)
            and (index + 1 == len(tokens) or tokens[index + 1].line != token.line)
        )
        if batch or token.token_type == TokenType.SEMICOLON:
            if index > start:
                yield tokens[start:index]
            start = index + 1
    if start < len(tokens):
        yield tokens[start:]


def check(path, source, add):
    name = dialect(path)
    try:
        db = Dialect.get_or_raise(name)
        tokens = (
            BatchTokenizer(dialect=db).tokenize(source)
            if name == "tsql"
            else db.tokenize(source)
        )
        if len(tokens) > 40000:
            raise ValueError("SQL token limit exceeded.")
        parser = parser_class(name)(
            dialect=db,
            error_level=ErrorLevel.IMMEDIATE,
            max_nodes=60000,
            error_message_context=0,
        )
        for part in statements(tokens, name == "tsql"):
            try:
                expressions = parser.parse(part, source)
                if any(isinstance(stmt, exp.Command) for stmt in expressions):
                    raise UnsupportedSQL()
            except (ParseError, UnsupportedSQL) as exc:
                line = part[0].line
                if isinstance(exc, ParseError) and exc.errors:
                    line = exc.errors[0].get("line") or line
                syntax(add, line)
                continue
            context = sha256(
                source[part[0].start : part[-1].end + 1].encode()
            ).hexdigest()
            for statement in expressions:
                if statement is None:
                    continue
                for node in statement.walk():
                    if not isinstance(node, (exp.Null, exp.Delete, exp.Update)):
                        continue
                    rule = statement_rule(node, name)
                    line = node.meta.get("line")
                    if rule and line:
                        rule.report(add, line, context)
    except TokenError:
        syntax(add, 1)
    except (
        SqlglotError,
        TypeError,
        IndexError,
        AttributeError,
        ArithmeticError,
    ) as exc:
        raise ValueError("SQL check did not finish.") from exc
