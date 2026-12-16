"""Bounded Python data flow and repository-local signature matching. No imports of target code."""

import ast
import hashlib
import inspect
from collections import Counter, defaultdict
from pathlib import PurePosixPath

from . import rules

UNKNOWN = ("unknown",)
NONE = ("none",)
NUMBER = ("number",)
ZERO = ("number", 0)
FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)


def signature(fn):
    args = fn.args
    params = []
    typ = inspect.Parameter
    positional = args.posonlyargs + args.args

    def add(arg, kind, optional=False):
        params.append(typ(arg.arg, kind, default=None if optional else typ.empty))

    for i, arg in enumerate(positional):
        add(
            arg,
            typ.POSITIONAL_ONLY
            if i < len(args.posonlyargs)
            else typ.POSITIONAL_OR_KEYWORD,
            i >= len(positional) - len(args.defaults),
        )
    if args.vararg:
        add(args.vararg, typ.VAR_POSITIONAL)
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        add(arg, typ.KEYWORD_ONLY, default is not None)
    if args.kwarg:
        add(args.kwarg, typ.VAR_KEYWORD)
    return inspect.Signature(params)


def imports(path, node):
    if isinstance(node, ast.Import):
        for alias in node.names:
            if alias.asname or "." not in alias.name:
                yield alias.asname or alias.name, alias.name.replace(".", "/"), None
    elif isinstance(node, ast.ImportFrom) and node.module:
        root = PurePosixPath()
        if node.level:
            parents = PurePosixPath(path).parents
            if node.level > len(parents):
                return
            root = parents[node.level - 1]
        module = (root / node.module.replace(".", "/")).as_posix()
        for alias in node.names:
            yield alias.asname or alias.name, module, alias.name


def ref_key(module, symbol):
    return hashlib.sha256((module + "\0" + symbol).encode()).hexdigest()


def direct_calls(tree, path, names):
    """Recognize potential calls even inside flow constructs we do not interpret."""
    calls = []
    for node in ast.walk(tree):
        for alias, mod, symbol in imports(path, node):
            if len(names[alias]) < 16:
                names[alias].add((mod, symbol))
        if isinstance(node, ast.Call):
            calls.append(node)
    for call in calls:
        func = call.func
        if isinstance(func, ast.Name):
            for mod, symbol in names.get(func.id, ()):
                if symbol:
                    yield call, mod, symbol
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            for mod, symbol in names.get(func.value.id, ()):
                if not symbol:
                    yield call, mod, func.attr


def assigned(node):
    if isinstance(node, (*FUNCTIONS, ast.ClassDef)):
        yield node.name
    elif isinstance(node, (ast.Import, ast.ImportFrom)):
        for alias in node.names:
            yield alias.asname or alias.name.split(".")[0]
    else:
        for child in ast.walk(node):
            if isinstance(child, ast.Name) and isinstance(
                child.ctx, (ast.Store, ast.Del)
            ):
                yield child.id


def join(left, right):
    if left is None or right is None:
        return right if left is None else left
    return {k: v for k, v in left.items() if right.get(k) == v}


class LimitReached(Exception):
    """Stop analysis without reporting a clean result."""


class Flow:
    def __init__(self, path, functions):
        self.path = path
        self.functions = functions
        self.found = []
        self.owner = ""
        self.steps = 0
        self.calls = {}
        self.aliases = defaultdict(set)

    def tick(self):
        self.steps += 1
        if self.steps > 50000:
            raise LimitReached

    def issue(self, node, rule):
        if len(self.found) >= 51:
            return
        key = hashlib.sha256((self.owner + "\0" + ast.dump(node)).encode()).hexdigest()
        self.found.append(
            dict(
                path=self.path,
                line=node.lineno,
                title=rule.title,
                role="QA",
                origin="Local checks",
                status=rule.status,
                severity=rule.severity,
                evidence=rule.evidence,
                impact=rule.impact,
                fix=rule.fix,
                ruleContext=key,
            )
        )

    def value(self, node, env):
        self.tick()
        if node is None:
            return UNKNOWN
        if isinstance(node, ast.Name):
            return env.get(node.id, UNKNOWN)
        if isinstance(node, ast.Constant):
            if node.value is None:
                return NONE
            if isinstance(node.value, str):
                return ("text", len(node.value))
            if isinstance(node.value, (int, float)):
                return ZERO if node.value == 0 else NUMBER
        if isinstance(node, ast.Tuple) and not any(
            isinstance(x, ast.Starred) for x in node.elts
        ):
            return ("tuple", len(node.elts))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            operand = self.value(node.operand, env)
            return operand if operand[0] == "number" else UNKNOWN
        if isinstance(node, ast.Attribute):
            base = self.value(node.value, env)
            if base[0] == "module":
                return ("function", base[1], node.attr)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            a, b = self.value(node.left, env), self.value(node.right, env)
            if a[0] == b[0] == "number":
                return NUMBER
            if a[0] == b[0] == "text":
                return ("text", a[1] + b[1])
        return UNKNOWN

    def check(self, node, env):
        self.tick()
        if node is None or len(self.found) >= 51:
            return
        if isinstance(
            node,
            (
                ast.Lambda,
                ast.GeneratorExp,
                ast.ListComp,
                ast.SetComp,
                ast.DictComp,
                ast.NamedExpr,
            ),
        ):
            return
        if isinstance(node, ast.IfExp):
            self.check(node.test, env)
            yes, no = self.split(node.test, env)
            for sub, branch in ((node.body, yes), (node.orelse, no)):
                if branch is not None:
                    self.check(sub, branch)
            return
        if isinstance(node, ast.BoolOp):
            for term in node.values:
                if env is None:
                    break
                self.check(term, env)
                env = self.split(term, env)[int(isinstance(node.op, ast.Or))]
            return
        if isinstance(node, (ast.Attribute, ast.Subscript, ast.Call)):
            base = self.value(
                node.func if isinstance(node, ast.Call) else node.value, env
            )
            if base == NONE and not (
                isinstance(node, ast.Attribute) and node.attr.startswith("__")
            ):
                self.issue(node, rules.NONE_USE)
            elif isinstance(node, ast.Subscript) and base[0] in ("text", "tuple"):
                part = node.slice
                negative = isinstance(part, ast.UnaryOp) and isinstance(
                    part.op, ast.USub
                )
                literal = part.operand if negative else part
                if isinstance(literal, ast.Constant) and type(literal.value) is int:
                    index = literal.value * (-1 if negative else 1)
                    if not -base[1] <= index < base[1]:
                        self.issue(node, rules.BAD_INDEX)
            elif isinstance(node, ast.Call) and base[0] == "function":
                definition = self.functions.get(base[1:])
                self.calls[node] = (base[1:], False)
                if (
                    definition
                    and not any(isinstance(arg, ast.Starred) for arg in node.args)
                    and all(kw.arg for kw in node.keywords)
                ):
                    self.calls[node] = (base[1:], True)
                    try:
                        definition.bind(
                            *([None] * len(node.args)),
                            **{kw.arg: None for kw in node.keywords},
                        )
                    except TypeError:
                        self.issue(node, rules.BAD_CALL)
        if isinstance(node, ast.BinOp) and isinstance(
            node.op, (ast.Div, ast.FloorDiv, ast.Mod)
        ):
            if (
                self.value(node.right, env) == ZERO
                and self.value(node.left, env)[0] == "number"
            ):
                self.issue(node, rules.ZERO_OPERAND)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            if {self.value(node.left, env)[0], self.value(node.right, env)[0]} == {
                "text",
                "number",
            }:
                self.issue(node, rules.MIXED_ADD)
        for child in ast.iter_child_nodes(node):
            self.check(child, env)

    def split(self, test, env):
        self.tick()
        if isinstance(test, ast.BoolOp):
            is_and = isinstance(test.op, ast.And)
            finished = None
            for sub in test.values:
                if env is None:
                    break
                yes, no = self.split(sub, env)
                env, done = (yes, no) if is_and else (no, yes)
                finished = join(finished, done)
            return (env, finished) if is_and else (finished, env)
        if (
            isinstance(test, ast.Compare)
            and len(test.ops) == 1
            and isinstance(test.ops[0], (ast.Eq, ast.NotEq))
        ):
            a, b = self.value(test.left, env), self.value(test.comparators[0], env)
            if a in (NONE, ZERO) and b in (NONE, ZERO):
                truth = (a == b) == isinstance(test.ops[0], ast.Eq)
                return (env.copy(), None) if truth else (None, env.copy())
        if isinstance(test, ast.UnaryOp) and isinstance(test.op, ast.Not):
            return self.split(test.operand, env)[::-1]
        if isinstance(test, ast.Constant):
            return (env.copy(), None) if test.value else (None, env.copy())
        yes, no = env.copy(), env.copy()
        if (
            isinstance(test, ast.Compare)
            and len(test.ops) == 1
            and isinstance(test.ops[0], (ast.Is, ast.IsNot))
        ):
            var, other = test.left, test.comparators[0]
            if isinstance(other, ast.Name):
                var, other = other, var
            if (
                isinstance(var, ast.Name)
                and isinstance(other, ast.Constant)
                and other.value is None
            ):
                current = env.get(var.id, UNKNOWN)
                yes[var.id] = NONE
                if current == NONE:
                    no = None
                elif current != UNKNOWN:
                    yes = None
                if isinstance(test.ops[0], ast.IsNot):
                    return no, yes
        if isinstance(test, ast.Name) and env.get(test.id) in (NONE, ZERO):
            yes = None
        return yes, no

    def block(self, body, env):
        for node in body:
            self.tick()
            if len(self.found) >= 51 or env is None:
                break
            if len(env) > 512:
                raise LimitReached
            if isinstance(node, (*FUNCTIONS, ast.ClassDef)):
                env.pop(node.name, None)
                continue
            if any(isinstance(n, ast.NamedExpr) for n in ast.walk(node)):
                env.clear()
                continue
            if isinstance(node, (ast.Return, ast.Raise)):
                self.check(
                    node.value if isinstance(node, ast.Return) else node.exc, env
                )
                return None
            if isinstance(node, ast.If):
                self.check(node.test, env)
                yes, no = self.split(node.test, env)
                env = join(self.block(node.body, yes), self.block(node.orelse, no))
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                self.check(node.value, env)
                fact = self.value(node.value, env)
                for target in (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                ):
                    if isinstance(target, ast.Name):
                        env[target.id] = fact
                        if (
                            fact[0] in ("function", "module")
                            and len(self.aliases[target.id]) < 16
                        ):
                            self.aliases[target.id].add(
                                (fact[1], fact[2] if fact[0] == "function" else None)
                            )
                    else:
                        for name in assigned(target):
                            env.pop(name, None)
            elif isinstance(node, ast.Expr):
                self.check(node.value, env)
            elif isinstance(node, ast.Assert):
                self.check(node.test, env)
                env = self.split(node.test, env)[0]
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for name in assigned(node):
                    env.pop(name, None)
                for name, mod, symbol in imports(self.path, node):
                    env[name] = ("function", mod, symbol) if symbol else ("module", mod)
            elif not isinstance(node, ast.Pass):
                # Loops, exception handlers and mutation require a wider analysis.
                env.clear()
        return env

    def run(self, tree):
        env = self.block(tree.body, {}) or {}
        available = {k: v for k, v in env.items() if v[0] in ("function", "module")}
        for node in tree.body:
            methods = node.body if isinstance(node, ast.ClassDef) else [node]
            for fn in methods:
                if not isinstance(fn, FUNCTIONS):
                    continue
                self.owner = (node.name + "." if node is not fn else "") + fn.name
                local = {
                    arg.arg for arg in ast.walk(fn.args) if isinstance(arg, ast.arg)
                }
                for sub in fn.body:
                    local.update(assigned(sub))
                self.block(
                    fn.body, {k: v for k, v in available.items() if k not in local}
                )
        return self.found


class Project:
    """Summarize every eligible Python module before checking any caller."""

    def __init__(self, files, literal_modules=()):
        self.incomplete = set()
        self.references = {}
        self.literal_modules = set(literal_modules)
        self.files = files
        self.functions = {}
        self.symbols = {}
        self.dependencies = defaultdict(set)
        for path, src in files.items():
            tree = self.parse(path, src)
            if tree is None:
                if path.endswith(".py") and path not in self.literal_modules:
                    self.incomplete.add(path)
                continue
            mod = path[:-3].removesuffix("/__init__")
            names = Counter(k for node in tree.body for k in assigned(node))
            ambiguous = mod + "/__init__.py" in files and mod + ".py" in files
            if not ambiguous and "*" not in names and "__getattr__" not in names:
                self.symbols[mod] = names
            for node in tree.body:
                if (
                    not ambiguous
                    and isinstance(node, FUNCTIONS)
                    and not node.decorator_list
                    and names[node.name] == 1
                ):
                    try:
                        self.functions[mod, node.name] = signature(node)
                    except ValueError:
                        pass
            for node in ast.walk(tree):
                for _, module, _ in imports(path, node):
                    self.dependencies[path].update(
                        [module + ".py", module + "/__init__.py"]
                    )

        self.unavailable = self.incomplete.copy()

    @staticmethod
    def parse(path, source):
        if not path.endswith(".py") or "[REDACTED]" in source:
            return None
        try:
            return ast.parse(source)
        except (ValueError, SyntaxError, RecursionError, OverflowError):
            return None

    def check(self, path, previous=None):
        tree = self.parse(path, self.files[path])
        if tree is None:
            return []
        flow = Flow(path, self.functions)
        try:
            flow.run(tree)
        except (RecursionError, LimitReached):
            self.incomplete.add(path)
        if self.dependencies.get(path, set()) & self.unavailable:
            self.incomplete.add(path)
        # A verified call cannot vouch for other uses of the same function.
        # Count each AST site once, including calls in unsupported control flow.
        refs = {}

        def count(call, module, symbol, checked):
            stats = refs.setdefault(
                ref_key(module, symbol), {"checked": 0, "unknown": 0}
            )
            if checked:
                stats["checked"] += 1
                return
            # Swapping a valid and an invalid call between branches can leave
            # the totals unchanged. Compare argument shapes without saving names.
            stats["unknown"] += 1
            shape = (
                len(call.args),
                any(isinstance(a, ast.Starred) for a in call.args),
                sorted(k.arg or "**" for k in call.keywords),
            )
            fingerprint = hashlib.sha256(repr(shape).encode()).hexdigest()
            forms = stats.setdefault("forms", {})
            forms[fingerprint] = forms.get(fingerprint, 0) + 1

        for site, ((module, symbol), checked) in flow.calls.items():
            count(site, module, symbol, checked)
        for site, module, symbol in direct_calls(tree, path, flow.aliases):
            if site not in flow.calls:
                count(site, module, symbol, False)
            if (
                module in self.symbols
                and symbol not in self.symbols[module]
                and module + "/" + symbol + ".py" not in self.files
                and module + "/" + symbol + "/__init__.py" not in self.files
            ):
                self.incomplete.add(path)
        if refs:
            self.references[path] = refs
        if lost_binding(previous or {}, refs):
            self.incomplete.add(path)
        return flow.found


def lost_binding(before, after):
    """Require at least the previous coverage for calls that still exist."""
    for key, current in after.items():
        if key not in before:
            continue
        old = before[key]
        # v5.0 only stored whether any call to a symbol was checked.
        if isinstance(old, bool):
            old = {"checked": int(old), "unknown": int(not old)}
        if isinstance(current, bool):
            current = {"checked": int(current), "unknown": int(not current)}
        if (
            old["checked"]
            and current["unknown"]
            and (
                current["checked"] < old["checked"]
                or current["unknown"] > old["unknown"]
                or any(
                    n > old.get("forms", {}).get(form, 0)
                    for form, n in current.get("forms", {}).items()
                )
            )
        ):
            return True
    return False


def literal_module(text):
    # Only a module consisting entirely of literal constants can be proved to
    # contain no calls or functions without keeping any of the masked text.
    try:
        tree = ast.parse(text)
        return all(
            isinstance(n, ast.Assign)
            and isinstance(n.value, ast.Constant)
            and all(isinstance(t, ast.Name) for t in n.targets)
            for n in tree.body
        )
    except (ValueError, SyntaxError, RecursionError, OverflowError):
        return False
