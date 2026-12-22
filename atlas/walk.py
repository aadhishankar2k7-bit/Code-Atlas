"""A small, bounded model of Python operations for the Flow walkthrough.

Only syntax and plain values enter the model. A simulated record is a field
table, never an instance of the user's class. Calls must resolve statically
to a supported operation or a known source definition. Helpers share the
budget and are summarized at their caller in the selected graph.
"""

from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass

from . import symbols
from .engine import (
    MAX_AST_NODES,
    MAX_BYTES,
    MAX_FILE_BYTES,
    MAX_FILES,
    PythonAdapter,
    filename,
)
from .flow import _ExpansionLimit, _Flow

MAX_STEPS = 400
MAX_ITEMS = 256
MAX_WORK = 15_000
MAX_DEPTH = 12
MAX_TEXT = 2048
MAX_NAME = 120
NUMBERS = (bool, int, float)
SEQUENCES = (str, list, tuple)


class _Stop(Exception):
    """An operation that cannot be modeled faithfully within the limits."""


@dataclass(eq=False)
class _Record:
    scope: symbols._Scope
    fields: dict


def _snapshot(value, depth=0, budget=None):
    """Validate intermediate sizes and detach observations from later writes."""
    if budget is None:
        budget = [8192, 768]
    if depth > MAX_DEPTH or budget[0] < 0 or budget[1] < 1:
        raise _Stop("The variable snapshot is too large or deeply nested.")
    budget[1] -= 1
    kind = type(value)
    if kind is _Record:
        return _snapshot(value.fields, depth + 1, budget)
    if kind in (list, tuple, dict):
        if len(value) > MAX_ITEMS:
            raise _Stop(f"Collections are limited to {MAX_ITEMS} items.")
        if kind is dict:
            if any(type(k) is not str for k in value):
                raise _Stop("Only string dictionary keys are supported.")
            return {
                _snapshot(k, depth + 1, budget): _snapshot(v, depth + 1, budget)
                for k, v in value.items()
            }
        return [_snapshot(item, depth + 1, budget) for item in value]
    if kind is str:
        if len(value) > MAX_TEXT:
            raise _Stop("A text value is too long.")
        budget[0] -= len(value)
    elif kind is int:
        if value.bit_length() > 53:
            raise _Stop("This integer exceeds the viewer's exact range.")
        budget[0] -= 1 + value.bit_length() // 3
    elif kind is float:
        if not math.isfinite(value):
            raise _Stop("A calculation produced a non-finite number.")
        budget[0] -= 24
    elif kind is not bool and value is not None:
        raise _Stop("This value cannot be represented in the walkthrough.")
    if budget[0] < 0:
        raise _Stop("The variable snapshot is too large.")
    return value


class _TraceFlow(_Flow):
    """Capture actual Flow IDs, including distinct statements on one line."""

    def __init__(self, scope, path, text):
        super().__init__(scope, path, text)
        self.sites = {}
        try:
            self.build()
        except _ExpansionLimit as exc:
            raise _Stop("Flow expansion reached its limit.") from exc

    def statement(self, stmt, incoming):
        self.sites[stmt] = self.prefix + str(len(self.nodes))
        return super().statement(stmt, incoming)


_ARITHMETIC = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_COMPARE = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.In: lambda a, b: a in b,
    ast.NotIn: lambda a, b: a not in b,
}


def _binary(left, op, right):
    if type(left) in NUMBERS and type(right) in NUMBERS and type(op) in _ARITHMETIC:
        if isinstance(op, ast.Pow) and (type(right) is not int or abs(right) > 32):
            raise _Stop("Only small integer exponents are supported.")
        value = _ARITHMETIC[type(op)](left, right)
    elif isinstance(op, ast.Add) and type(left) in SEQUENCES and type(right) is type(left):
        value = left + right
    elif isinstance(op, ast.Mult):
        if type(right) in SEQUENCES:
            left, right = right, left
        if type(left) not in SEQUENCES or type(right) is not int or abs(right) > MAX_ITEMS:
            raise _Stop("Unsupported or oversized repetition.")
        if len(left) * right > (MAX_TEXT if type(left) is str else MAX_ITEMS):
            raise _Stop("The repeated value is too large.")
        value = left * right
    else:
        raise _Stop(f"Unsupported operands for {type(op).__name__}.")
    _snapshot(value)
    return value


def _signature(node):
    if isinstance(node, ast.Module):
        return [], {}
    args = node.args
    if args.vararg or args.kwarg:
        raise _Stop("Variable-length parameter lists are unsupported.")
    names = [a.arg for a in args.posonlyargs + args.args]
    defaults = dict(zip(names[len(names) - len(args.defaults) :], args.defaults))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        names.append(arg.arg)
        if default is not None:
            defaults[arg.arg] = default
    if len(names) > 48 or any(len(name) > MAX_NAME for name in names):
        raise _Stop("The parameter list is too large.")
    if len(set(names)) != len(names):
        raise _Stop("Duplicate parameter names are unsupported.")
    return names, defaults


def _body(node):
    return node.body[1:] if ast.get_docstring(node, clean=False) is not None else node.body


class _Walker:
    def __init__(self, path, text, tree, scope, sources):
        self.index = symbols._Index()
        self.definitions = {}
        self.steps = []
        self.work = MAX_WORK
        self.depth = 0
        self.env = {}
        self.site = None
        self._index(path, tree, text, sources)
        self.context = self.by_id[scope]
        self.root = self.definitions[scope]
        self.graph = _TraceFlow(self.root, path, text)
        self.site = self.graph.nodes[0]["id"]
        self.lines = {node["id"]: node["line"] for node in self.graph.nodes}

    def _index(self, path, tree, text, sources):
        # Reuse the architecture resolver. No filesystem paths are opened.
        if not isinstance(sources, dict) or len(sources) > MAX_FILES:
            raise _Stop("Choose a smaller collection of Python files.")
        size = len(text.encode())
        count = sum(1 for _ in ast.walk(tree))
        trees = {path: (tree, text)}
        for other, source in sources.items():
            if other == path or not other.lower().endswith((".py", ".pyw", ".pyi")):
                continue
            other = filename(other)
            size += len(source.encode())
            if size > MAX_BYTES:
                raise _Stop("Choose a smaller collection of Python files.")
            try:
                module, n = PythonAdapter.parse(other, source)
            except (SyntaxError, ValueError, RecursionError, OverflowError):
                continue
            count += n
            if count > MAX_AST_NODES:
                raise _Stop("Too many syntax nodes for a walkthrough.")
            trees[other] = module, source
        for file, (module, source) in trees.items():
            self.index.scan(file, module, source)
            self.definitions["file:" + file] = module
            for node in ast.walk(module):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    self.definitions[f"{file}:{node.lineno}:{node.name}"] = node
        symbols._link_imports(self.index)
        symbols._mark_factories(self.index)
        symbols._invalidate_writes(self.index)
        scopes = [*self.index.modules.values(), *self.index.scopes]
        self.by_id = {s.node["id"]: s for s in scopes}

    def tick(self):
        self.work -= 1
        if self.work < 0:
            raise _Stop("The walkthrough reached its operation limit.")

    def emit(self, message):
        self.tick()
        if self.depth:
            return
        if len(self.steps) >= MAX_STEPS:
            raise _Stop(f"Paused after {MAX_STEPS} steps.")
        self.steps.append(
            {
                "id": self.site,
                "line": self.lines[self.site],
                "values": _snapshot(self.env),
                "message": message,
            }
        )

    def assign(self, target, value):
        if isinstance(target, ast.Name):
            if len(target.id) > MAX_NAME:
                raise _Stop("A variable name is too long.")
            self.env[target.id] = value
        elif isinstance(target, (ast.List, ast.Tuple)) and type(value) in SEQUENCES:
            if len(target.elts) != len(value):
                raise _Stop("Unpacking needs a matching number of items.")
            for part, element in zip(target.elts, value):
                self.assign(part, element)
        else:
            raise _Stop("Only local assignments and simple unpacking are supported.")
        _snapshot(self.env)

    def block(self, body):
        for stmt in body:
            self.tick()
            if not self.depth:
                self.site = self.graph.sites[stmt]
            if isinstance(stmt, ast.If):
                yes = bool(self.expr(stmt.test))
                self.emit("True" if yes else "False")
                signal = self.block(stmt.body if yes else stmt.orelse)
                if signal:
                    return signal
            elif isinstance(stmt, (ast.While, ast.For)):
                signal = self.loop(stmt)
                if signal:
                    return signal
            elif isinstance(stmt, ast.Return):
                value = self.expr(stmt.value) if stmt.value else None
                self.emit("Return")
                return "return", value
            elif isinstance(stmt, (ast.Break, ast.Continue)):
                reason = type(stmt).__name__
                self.emit(reason)
                return reason.lower(), None
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                if isinstance(stmt, ast.AugAssign):
                    previous = self.expr(stmt.target)
                    if type(previous) is list:
                        raise _Stop("In-place list changes are unsupported.")
                    value = _binary(previous, stmt.op, self.expr(stmt.value))
                else:
                    if stmt.value is None:
                        self.emit("Annotation only")
                        continue
                    value = self.expr(stmt.value)
                for target in targets:
                    self.assign(target, value)
                name = targets[0].id if isinstance(targets[0], ast.Name) else "variables"
                self.emit(f"Set {name}")
            elif isinstance(stmt, ast.Expr):
                call = stmt.value
                if (
                    isinstance(call, ast.Call)
                    and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "append"
                    and len(call.args) == 1
                    and not call.keywords
                ):
                    target = self.expr(call.func.value)
                    if type(target) is not list:
                        raise _Stop("Only plain lists support append in this model.")
                    value = self.expr(call.args[0])
                    target.append(value)
                    try:
                        _snapshot(target)
                        _snapshot(self.env)
                    except _Stop:
                        target.pop()
                        raise
                    self.emit("Append to list")
                else:
                    self.expr(stmt.value)
                    self.emit("Expression")
            elif isinstance(stmt, ast.Assert):
                if not self.expr(stmt.test):
                    raise _Stop("Assertion failed.")
                self.emit("Assertion passed")
            elif isinstance(stmt, ast.Pass):
                self.emit("Pass")
            elif isinstance(stmt, (ast.ImportFrom, ast.Import, ast.FunctionDef, ast.ClassDef)):
                self.emit("Declaration only. No module or definition code runs.")
            else:
                raise _Stop(f"Unsupported statement: {type(stmt).__name__}.")
        return None

    def loop(self, stmt):
        head = self.site
        is_for = isinstance(stmt, ast.For)
        if is_for:
            values = iter(self.iterable(stmt.iter))
        while True:
            self.site = head
            if is_for:
                try:
                    item = next(values)
                except StopIteration:
                    self.emit("Done")
                    break
                self.assign(stmt.target, item)
                self.emit("Next")
            else:
                test = bool(self.expr(stmt.test))
                self.emit("True" if test else "False")
                if not test:
                    break
            signal = self.block(stmt.body)
            if signal:
                if signal[0] == "return":
                    return signal
                if signal[0] == "break":
                    return None
        return self.block(stmt.orelse)

    def iterable(self, node):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in ("range", "enumerate", "zip")
        ):
            name = node.func.id
            if self.resolve(node.func) != name or node.keywords or len(node.args) > 8:
                raise _Stop(f"Unsupported {name} call.")
            if name == "range":
                args = [self.expr(a) for a in node.args]
                if not 1 <= len(args) <= 3 or not all(type(v) is int for v in args):
                    raise _Stop("range needs one to three integers.")
                values = range(*args)
            elif name == "enumerate" and 1 <= len(node.args) <= 2:
                start = self.expr(node.args[1]) if len(node.args) > 1 else 0
                values = list(enumerate(self.iterable(node.args[0]), start))
            elif name == "zip":
                values = list(zip(*(self.iterable(a) for a in node.args)))
            else:
                raise _Stop(f"Unsupported {name} arguments.")
        else:
            values = self.expr(node)
            if type(values) not in (*SEQUENCES, dict):
                raise _Stop("This value cannot be iterated.")
        if len(values) > MAX_ITEMS:
            raise _Stop(f"Loops are limited to {MAX_ITEMS} items.")
        return values

    def comprehension(self, node):
        if len(node.generators) != 1 or node.generators[0].is_async:
            raise _Stop("Only single-loop comprehensions are supported.")
        gen = node.generators[0]
        values = self.iterable(gen.iter)
        old = self.env
        self.env = old.copy()
        try:
            result = []
            for value in values:
                self.assign(gen.target, value)
                if all(self.expr(test) for test in gen.ifs):
                    result.append(self.expr(node.elt))
            return result
        finally:
            self.env = old

    def expr(self, node):
        self.tick()
        value = self.expression(node)
        _snapshot(value)
        return value

    def expression(self, node):
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in self.env:
                raise _Stop(f"Unknown value for {node.id[:MAX_NAME]}.")
            return self.env[node.id]
        if isinstance(node, (ast.Tuple, ast.List)):
            if len(node.elts) > MAX_ITEMS:
                raise _Stop("Collection literal is too large.")
            values = [self.expr(v) for v in node.elts]
            return tuple(values) if isinstance(node, ast.Tuple) else values
        if isinstance(node, ast.Dict):
            if len(node.keys) > MAX_ITEMS or None in node.keys:
                raise _Stop("Unsupported dictionary literal.")
            return {self.expr(k): self.expr(v) for k, v in zip(node.keys, node.values)}
        if isinstance(node, ast.Subscript):
            value = self.expr(node.value)
            if type(value) not in (*SEQUENCES, dict):
                raise _Stop("Only sequences and dictionaries can be indexed.")
            key = node.slice
            if isinstance(key, ast.Slice):
                return value[
                    slice(*(self.expr(v) if v else None for v in (key.lower, key.upper, key.step)))
                ]
            return value[self.expr(key)]
        if isinstance(node, ast.Attribute):
            record = self.expr(node.value)
            if type(record) is _Record and node.attr in record.fields:
                return record.fields[node.attr]
            raise _Stop("Dynamic attribute access is unsupported.")
        if isinstance(node, ast.BinOp):
            return _binary(self.expr(node.left), node.op, self.expr(node.right))
        if isinstance(node, ast.UnaryOp):
            value = self.expr(node.operand)
            if isinstance(node.op, ast.Not):
                return not value
            if type(value) in NUMBERS and isinstance(node.op, (ast.USub, ast.UAdd)):
                return -value if isinstance(node.op, ast.USub) else +value
        if isinstance(node, ast.BoolOp):
            for operand in node.values:
                value = self.expr(operand)
                if bool(value) == isinstance(node.op, ast.Or):
                    break
            return value
        if isinstance(node, ast.IfExp):
            return self.expr(node.body if self.expr(node.test) else node.orelse)
        if isinstance(node, ast.Compare):
            left = self.expr(node.left)
            for op, expr in zip(node.ops, node.comparators):
                right = self.expr(expr)
                if type(op) in _COMPARE:
                    match = _COMPARE[type(op)](left, right)
                elif isinstance(op, (ast.Is, ast.IsNot)) and (right is None or type(right) is bool):
                    match = (left is right) == isinstance(op, ast.Is)
                else:
                    raise _Stop("Object identity comparisons are unsupported.")
                if not match:
                    return False
                left = right
            return True
        if isinstance(node, ast.JoinedStr):
            value = ""
            for part in node.values:
                if isinstance(part, ast.FormattedValue):
                    spec = self.expr(part.format_spec) if part.format_spec else ""
                    item = self.expr(part.value)
                    if (
                        type(item) not in (*NUMBERS, str)
                        or part.conversion != -1
                        or not re.fullmatch(r"0?[0-9]{0,2}(?:\.[0-9]{1,2})?[dfs]?", spec)
                    ):
                        raise _Stop("Unsupported formatted string.")
                    value += format(item, spec)
                else:
                    value += self.expr(part)
                _snapshot(value)
            return value
        if isinstance(node, ast.ListComp):
            return self.comprehension(node)
        if isinstance(node, ast.Call):
            return self.call(node)
        raise _Stop(f"Unsupported expression: {type(node).__name__}.")

    def resolve(self, expr):
        if isinstance(expr, ast.Name) and expr.id in self.env:
            raise _Stop("Dynamic calls are unsupported.")
        try:
            target = symbols._resolve(self.context, expr)
            if not target.instance:
                return target.scope
        except symbols._Unknown as exc:
            if str(exc) == "builtin" and isinstance(expr, ast.Name):
                return expr.id
        name = expr.id if isinstance(expr, ast.Name) else "dynamic target"
        raise _Stop(f"Cannot resolve {name[:MAX_NAME]} to a local definition.")

    def call(self, node):
        if len(node.args) + len(node.keywords) > 48 or any(k.arg is None for k in node.keywords):
            raise _Stop("Unsupported call arguments.")
        func = node.func
        receiver = None
        if isinstance(func, ast.Attribute):
            if isinstance(func.value, ast.Name) and func.value.id not in self.env:
                target = self.resolve(func)
            else:
                receiver = self.expr(func.value)
                if (
                    type(receiver) is dict
                    and func.attr == "get"
                    and not node.keywords
                    and 1 <= len(node.args) <= 2
                ):
                    return receiver.get(*(self.expr(a) for a in node.args))
                if type(receiver) is not _Record or func.attr in receiver.fields:
                    raise _Stop(f"Dynamic method {func.attr[:MAX_NAME]} is unsupported.")
                try:
                    target = symbols._bound(receiver.scope, func.attr, [], 0).scope
                except symbols._Unknown as exc:
                    raise _Stop("Cannot resolve this method.") from exc
        elif isinstance(func, ast.Name):
            target = self.resolve(func)
        else:
            raise _Stop("Dynamic calls are unsupported.")
        if type(target) is str:
            if node.keywords:
                raise _Stop("Only positional arguments are supported for built-ins.")
            if target in ("sum", "min", "max", "list", "tuple") and len(node.args) == 1:
                arg = node.args[0]
                values = (
                    self.comprehension(arg)
                    if isinstance(arg, ast.GeneratorExp)
                    else self.iterable(arg)
                )
                _snapshot(list(values))
                return {"sum": sum, "min": min, "max": max, "list": list, "tuple": tuple}[target](
                    values
                )
            if target in ("len", "abs", "min", "max", "bool", "round"):
                args = [self.expr(a) for a in node.args]
                if (
                    target == "round"
                    and len(args) > 1
                    and (type(args[1]) is not int or abs(args[1]) > 32)
                ):
                    raise _Stop("This rounding precision is unsupported.")
                return {
                    "len": len,
                    "abs": abs,
                    "min": min,
                    "max": max,
                    "bool": bool,
                    "round": round,
                }[target](*args)
            raise _Stop(f"Call to {target} is unsupported.")
        args = [self.expr(a) for a in node.args]
        if receiver is not None:
            args.insert(0, receiver)
        kwargs = {kw.arg: self.expr(kw.value) for kw in node.keywords}
        if len(kwargs) != len(node.keywords):
            raise _Stop("A keyword appears more than once.")
        if target.kind == "class":
            node = self.definitions[target.node["id"]]
            if (
                target.custom_factory
                or node.bases
                or any(
                    not isinstance(item, ast.FunctionDef)
                    or item.decorator_list
                    or (item.name.startswith("__") and item.name != "__init__")
                    for item in _body(node)
                )
            ):
                raise _Stop("Only simple record classes are supported.")
            try:
                init = symbols._bound(target, "__init__", [], 0).scope
            except symbols._Unknown as exc:
                raise _Stop("No unique record initializer was found.") from exc
            record = _Record(target, {})
            self.invoke(init, [record, *args], kwargs, record)
            return record
        return self.invoke(target, args, kwargs)

    def bind(self, function, args, kwargs):
        names, defaults = _signature(function)
        if isinstance(function, ast.Module):
            return {}
        positional = function.args.posonlyargs + function.args.args
        if len(args) > len(positional) or any(k.arg in kwargs for k in function.args.posonlyargs):
            raise _Stop("Invalid positional arguments.")
        params = dict(zip(names, args))
        if any(k in params or k not in names for k in kwargs):
            raise _Stop("Unexpected or duplicate argument.")
        params.update(kwargs)
        for name in names:
            if name not in params:
                default = defaults.get(name)
                if not isinstance(default, ast.Constant):
                    raise _Stop(f"Provide a value for {name}.")
                params[name] = default.value
        _snapshot(params)
        return params

    def invoke(self, target, args, kwargs, record=None):
        function = self.definitions[target.node["id"]]
        if self.depth >= MAX_DEPTH:
            raise _Stop("The helper call depth limit was reached.")
        if not isinstance(function, ast.FunctionDef) or function.decorator_list:
            raise _Stop("Only undecorated Python helpers are supported.")
        params = self.bind(function, args, kwargs)
        old = self.env, self.context
        self.env, self.context = params, target
        self.depth += 1
        try:
            if record is not None:
                for stmt in _body(function):
                    if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
                        raise _Stop("Record constructors can only assign fields.")
                    field = stmt.targets[0]
                    if (
                        not isinstance(field, ast.Attribute)
                        or not isinstance(field.value, ast.Name)
                        or params.get(field.value.id) is not record
                        or field.attr.startswith("__")
                    ):
                        raise _Stop("Unsupported record field.")
                    record.fields[field.attr] = self.expr(stmt.value)
                    _snapshot(record)
                return None
            signal = self.block(_body(function))
            return signal[1] if signal else None
        except _Stop as exc:
            raise _Stop(f"{function.name[:MAX_NAME]} → {exc}") from exc
        finally:
            self.depth -= 1
            self.env, self.context = old

    def run(self, inputs):
        # Top-level positional-only parameters can be supplied by name in
        # the JSON form. Convert them before binding the model's local frame.
        args = []
        kwargs = inputs.copy()
        if not isinstance(self.root, ast.Module):
            for param in self.root.args.posonlyargs:
                if param.arg not in kwargs:
                    break
                args.append(kwargs.pop(param.arg))
        self.env = self.bind(self.root, args, kwargs)
        self.emit("Start")
        signal = self.block(_body(self.root))
        result = signal[1] if signal else None
        end = next(
            (n for n in self.graph.nodes if n["kind"] == "exit" and n["label"] == "Exit"), None
        )
        if not end:
            raise _Stop("No ordinary exit is available.")
        self.site = end["id"]
        self.emit("Exit")
        return _snapshot(result)


def walk(path, text, scope, inputs=None, sources=None):
    """Describe the inputs, or trace a bounded path for one JSON argument map."""
    path = filename(path)
    if len(text.encode()) > MAX_FILE_BYTES:
        raise ValueError("This file is too large for a walkthrough.")
    tree, count = PythonAdapter.parse(path, text)
    if count > MAX_AST_NODES:
        raise ValueError("Too many syntax elements for a walkthrough.")
    node = (
        tree
        if scope == "file:" + path
        else next(
            (
                n
                for n in ast.walk(tree)
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and scope == f"{path}:{n.lineno}:{n.name}"
            ),
            None,
        )
    )
    if node is None:
        raise ValueError("Choose a Python function or file.")
    result = {"steps": [], "parameters": [], "status": "stopped"}
    model = None
    try:
        if isinstance(node, ast.AsyncFunctionDef) or getattr(node, "decorator_list", None):
            raise _Stop("Choose a synchronous function without decorators.")
        names, defaults = _signature(node)
        result["parameters"] = names
        result["defaults"] = {
            k: _snapshot(v.value) for k, v in defaults.items() if isinstance(v, ast.Constant)
        }
        required = result["required"] = [k for k in names if k not in result["defaults"]]
        if inputs is None:
            return {**result, "status": "inputs", "message": "Enter parameter values as JSON."}
        if type(inputs) is not dict:
            raise _Stop("Use a JSON object keyed by parameter name.")
        inputs = _snapshot(inputs)
        if any(k not in names for k in inputs):
            return {**result, "status": "inputs", "message": "Remove unknown parameter names."}
        missing = [name for name in required if name not in inputs]
        if missing:
            return {**result, "status": "inputs", "message": "Provide " + ", ".join(missing) + "."}
        model = _Walker(path, text, tree, scope, sources if sources is not None else {})
        result["steps"] = model.steps
        result["result"] = model.run(inputs)
        result.update(status="complete", message="Walkthrough complete.")
        return result
    except _Stop as exc:
        message = str(exc)[:400]
    except (ArithmeticError, TypeError, ValueError, LookupError, RecursionError) as exc:
        message = f"Cannot model this operation ({type(exc).__name__})."
    if model and len(model.steps) < MAX_STEPS and model.site in model.lines:
        try:
            model.emit(message)
        except _Stop:
            pass
    return {**result, "message": message}
