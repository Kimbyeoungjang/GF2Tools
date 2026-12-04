"""Bounded, exact rational arithmetic for offline CalculateData research.

This is not the game's floating point interpreter or a runtime operand resolver.
The input grammar has no identifiers, function calls, attributes or executable code.
"""
from fractions import Fraction
import re

_TOKEN = re.compile(r'\{(?:p[1-9]\d*|0|[1-9]\d*)\}|(?:\d+(?:\.\d+)?|\.\d+)[dD]?|==|!=|<=|>=|[+*/%()?:<>-]')
_NUMBER = re.compile(r'(?:\d+(?:\.\d+)?|\.\d+)[dD]?\Z')
_OPERAND = re.compile(r'\{(0|[1-9]\d*)\}\Z')
_PARAMETER = re.compile(r'\{p([1-9]\d*)\}\Z')
_PRECEDENCE = {'==': 1, '!=': 1, '<': 2, '>': 2, '<=': 2, '>=': 2,
               '+': 3, '-': 3, '*': 4, '/': 4, '%': 4}


def parse(expression, *, template=False):
    if type(expression) is not str or not 0 < len(expression) <= 1024:
        raise ValueError('expression length')
    tokens = []
    pos = 0
    while pos < len(expression):
        if expression[pos].isspace():
            pos += 1
            continue
        match = _TOKEN.match(expression, pos)
        if match is None:
            raise ValueError(f'unsupported token at {pos}')
        tokens.append(match.group())
        pos = match.end()
    if not tokens or len(tokens) > 256:
        raise ValueError('token count')
    pos = 0

    def peek():
        return tokens[pos] if pos < len(tokens) else ''

    def take(expected=None):
        nonlocal pos
        token = peek()
        if not token or (expected is not None and token != expected):
            raise ValueError(f'expected {expected or "token"}')
        pos += 1
        return token

    def primary(depth):
        if depth > 32:
            raise ValueError('expression depth')
        token = take()
        if token == '(':
            result = expr(0, depth+1)
            take(')')
            return result
        if token in ('+', '-'):
            return ('unary'+token, primary(depth+1))
        match = _OPERAND.fullmatch(token)
        if match and len(match[1]) <= 2:
            return ('arg', int(match[1]))
        match = _PARAMETER.fullmatch(token)
        if template and match and len(match[1]) <= 2:
            return ('param', int(match[1]))
        if _NUMBER.fullmatch(token) and len(token) <= 40:
            return ('num', Fraction(token.rstrip('dD')))
        raise ValueError('invalid operand')

    def expr(minimum, depth):
        left = primary(depth)
        while peek() in _PRECEDENCE and _PRECEDENCE[peek()] >= minimum:
            op = take()
            right = expr(_PRECEDENCE[op]+1, depth+1)
            left = (op, left, right)
        if minimum == 0 and peek() == '?':
            take('?')
            yes = expr(0, depth+1)
            take(':')
            no = expr(0, depth+1)
            left = ('?:', left, yes, no)
        return left

    result = expr(0, 0)
    if peek():
        raise ValueError('trailing tokens')
    return result


def indexes(tree, kind='arg'):
    if tree[0] in ('arg', 'param', 'num'):
        return {tree[1]} if tree[0] == kind else set()
    return set().union(*(indexes(child, kind) for child in tree[1:]))


def substitute_parameters(tree, parameters):
    if tree[0] == 'param':
        return ('num', parameters[tree[1]])
    if tree[0] in ('arg', 'num'):
        return tree
    return (tree[0], *(substitute_parameters(child, parameters) for child in tree[1:]))


def normalize(tree):
    """Normalize signs on numeric literals only, not algebraic rearrangements."""
    if tree[0] in ('num', 'arg', 'param'):
        return tree
    children = tuple(normalize(child) for child in tree[1:])
    if tree[0] in ('unary-', 'unary+') and children[0][0] == 'num':
        return ('num', -children[0][1] if tree[0] == 'unary-' else children[0][1])
    return (tree[0], *children)


def number(value):
    if type(value) is int and abs(value).bit_length() <= 128:
        return Fraction(value)
    if type(value) is str and len(value) <= 40 and re.fullmatch(r'-?(?:\d+(?:\.\d+)?|\.\d+)', value):
        return Fraction(value)
    raise ValueError('explicit integer or decimal string required')


def evaluate(tree, operands):
    """Exact rational result; remainder truncates quotient toward zero.

    Ternary branches are lazy. Comparisons are permitted only as conditions,
    avoiding an assumption about numeric conversion of the game's booleans.
    """
    if type(operands) is not dict or any(type(k) is not int for k in operands) or set(operands) != indexes(tree):
        raise ValueError('operand index set mismatch')
    values = {k: number(v) for k, v in operands.items()}

    def run(node):
        op = node[0]
        if op == 'num':
            return node[1]
        if op == 'arg':
            return values[node[1]]
        if op == '?:':
            condition = run(node[1])
            if type(condition) is not bool:
                raise ValueError('non-comparison condition')
            return run(node[2] if condition else node[3])
        left = run(node[1])
        if type(left) is not Fraction:
            raise ValueError('boolean arithmetic')
        if op == 'unary-':
            return -left
        if op == 'unary+':
            return left
        right = run(node[2])
        if type(right) is not Fraction:
            raise ValueError('boolean arithmetic')
        if op == '==': return left == right
        if op == '!=': return left != right
        if op == '<': return left < right
        if op == '>': return left > right
        if op == '<=': return left <= right
        if op == '>=': return left >= right
        if op == '+': result = left + right
        elif op == '-': result = left - right
        elif op == '*': result = left * right
        elif op == '/': result = left / right
        elif op == '%': result = left - int(left / right)*right
        else: raise ValueError('unsupported operator')
        if max(result.numerator.bit_length(), result.denominator.bit_length()) > 4096:
            raise ValueError('arithmetic size limit')
        return result

    try:
        result = run(tree)
    except ZeroDivisionError as exc:
        raise ValueError('division by zero') from exc
    if type(result) is not Fraction:
        raise ValueError('boolean result')
    return result
