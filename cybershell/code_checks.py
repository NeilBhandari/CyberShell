"""Narrow AST checks on complete parse trees. Never evaluate project code."""

import re
from hashlib import sha256

from . import rules

SCRIPT = {"javascript", "typescript", "tsx"}
SUPPORTED = SCRIPT | {"java", "c", "cpp", "csharp"}
TYPES = {
    b"string",
    b"number",
    b"boolean",
    b"undefined",
    b"object",
    b"function",
    b"symbol",
    b"bigint",
}


def context(node):
    # Bind a decision to the expression and its named containers, even if
    # several methods have identical lines. Keep source out of the finding.
    parts = [node.text]
    for _ in range(64):
        node = node.parent
        if not node:
            break
        if node.type in {
            "function_definition",
            "function_declaration",
            "method_declaration",
            "method_definition",
            "class_declaration",
            "variable_declarator",
            "constructor_declaration",
            "function_expression",
            "struct_specifier",
            "class_specifier",
        }:
            name = node.child_by_field_name("name") or node.child_by_field_name(
                "declarator"
            )
            if name:
                parts.append(name.text)
    return sha256(b"\0".join(parts)).hexdigest()


def token(node):
    # Only inspect short names, literal spellings and operators, not entire subtrees.
    return node.text if node and node.end_byte - node.start_byte <= 80 else b""


def children(node):
    return [n for n in node.named_children if not n.is_extra]


def unwrap(node):
    while node and node.type in {
        "parenthesized_expression",
        "type_assertion",
        "as_expression",
        "satisfies_expression",
        "non_null_expression",
    }:
        parts = children(node)
        if not parts:
            break
        node = parts[-1] if node.type == "type_assertion" else parts[0]
    return node


def args(node):
    group = node.child_by_field_name("arguments")
    return (
        children(group)
        if group and group.type in {"arguments", "argument_list"}
        else None
    )


def signed(node):
    if (
        node.type in {"unary_expression", "prefix_unary_expression"}
        and node.child_count
    ):
        op = token(node.child(0))
        parts = children(node)
        if op in {b"-", b"+"} and len(parts) == 1:
            return (-1 if op == b"-" else 1), unwrap(parts[0])
    return 1, node


def integer(node):
    sign, literal = signed(node)
    if literal.type in {"number_literal", "decimal_integer_literal", "integer_literal"}:
        value = token(literal).rstrip(b"lLuU")
        if re.fullmatch(rb"0|[1-9][0-9]{0,8}", value):
            return sign * int(value)
    return None


def js_number(node):
    sign, literal = signed(unwrap(node))
    raw = token(literal)
    # Restrict digits to the range where decimal string order can be
    # reproduced without emulating JavaScript exponential notation.
    if literal.type == "number" and re.fullmatch(
        rb"(?:0|[1-9]\d{0,8})(?:\.\d{1,6})?", raw
    ):
        value = sign * float(raw)
        return int(value) if value.is_integer() else value
    return None


def arithmetic(node, op, left, right):
    a, b = integer(left), integer(right)
    if a is None or b is None:
        return
    if b == 0:
        return rules.INTEGER_ZERO
    parent = node.parent
    while parent and parent.type == "parenthesized_expression":
        parent = parent.parent
    if (
        op == b"/"
        and a % b
        and parent
        and parent.type in {"variable_declarator", "init_declarator"}
        and parent.parent
        and token(parent.parent.child_by_field_name("type"))
        in {b"double", b"float", b"decimal"}
    ):
        return rules.TRUNCATION


def java_call(node):
    values = args(node)
    if not values:
        return
    first = unwrap(values[0])
    if (
        node.type == "method_invocation"
        and len(values) == 1
        and first.type == "null_literal"
        and token(node.child_by_field_name("name")) == b"equals"
        and node.child_by_field_name("object")
    ):
        return rules.EQUALS_NULL
    if node.type == "object_creation_expression" and token(
        node.child_by_field_name("type")
    ) in {b"java.math.BigDecimal", b"BigDecimal"}:
        if first.type == "unary_expression" and token(
            first.child_by_field_name("operator")
        ) in {b"+", b"-"}:
            first = first.child_by_field_name("operand")
        if first and first.type == "decimal_floating_point_literal":
            return rules.DECIMAL


def builtin(node, name):
    if node.type == "identifier":
        return token(node) == name
    if node.type == "member_expression":
        return (
            token(node.child_by_field_name("object")) == b"Number"
            and token(node.child_by_field_name("property")) == name
        )
    return False


def invalid_type(node):
    if node.type in {"null", "true", "false", "number"}:
        return True
    if node.type in {"string", "template_string"}:
        raw = token(node)
        return bool(
            raw and b"\\" not in raw and b"${" not in raw and raw[1:-1] not in TYPES
        )
    return False


def script_equality(op, left, right):
    for value, other in ((left, right), (right, left)):
        if builtin(value, b"NaN"):
            return rules.NAN
        if value.type in {"object", "array"} and op in {b"===", b"!=="}:
            return rules.OBJECT
        if (
            value.type == "unary_expression"
            and token(value.child_by_field_name("operator")) == b"typeof"
        ):
            if invalid_type(other) or token(other) == b"undefined":
                return rules.TYPEOF


def script_call(node):
    values = args(node)
    if values is None:
        return
    first = unwrap(values[0]) if values else None
    async_function = (
        first
        and first.type in {"arrow_function", "function_expression"}
        and any(c.type == "async" for c in first.children)
    )
    if node.type == "new_expression":
        if (
            async_function
            and token(node.child_by_field_name("constructor")) == b"Promise"
        ):
            return rules.EXECUTOR
        return
    callee = unwrap(node.child_by_field_name("function"))
    if not callee or callee.type != "member_expression":
        return
    name = token(callee.child_by_field_name("property"))
    if name == b"forEach" and async_function:
        return rules.FOREACH
    if name == b"map" and first and builtin(first, b"parseInt"):
        return rules.RADIX
    if name in {b"sort", b"toSorted"} and not values:
        obj = unwrap(callee.child_by_field_name("object"))
        if obj and obj.type == "array":
            numbers = [js_number(part) for part in children(obj)]
            if None not in numbers and sorted(numbers) != sorted(numbers, key=str):
                return rules.SORT


def check(grammar, node):
    if node.type == "if_statement":
        body = node.child_by_field_name("consequence")
        if (
            body
            and body.type in {";", "empty_statement", "expression_statement"}
            and token(body) == b";"
        ):
            return rules.EMPTY_IF
    elif node.type == "binary_expression":
        op = token(node.child_by_field_name("operator"))
        if op not in {b"==", b"!=", b"===", b"!==", b"/", b"%"}:
            return
        left, right = (unwrap(node.child_by_field_name(k)) for k in ("left", "right"))
        if not left or not right:
            return
        if op in {b"/", b"%"}:
            if grammar not in SCRIPT:
                return arithmetic(node, op, left, right)
        elif grammar in SCRIPT:
            return script_equality(op, left, right)
        elif (
            grammar == "java"
            and "string_literal" in {left.type, right.type}
            and "null_literal" not in {left.type, right.type}
        ):
            return rules.IDENTITY
    elif grammar == "java" and node.type in {
        "method_invocation",
        "object_creation_expression",
    }:
        return java_call(node)
    elif grammar in SCRIPT and node.type in {"call_expression", "new_expression"}:
        return script_call(node)
