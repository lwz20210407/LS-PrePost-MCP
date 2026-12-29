"""Bounded native *macro blocks compiled for the existing reviewed cfile route.

This is not the native interactive picker or a general command interpreter.
Unresolved picks, expression defaults and interactive pauses fail preparation.
"""

import math
import re
import unicodedata

from .core.script_parameters import parse_numeric_default

NAME = r"[A-Za-z][A-Za-z0-9_]{0,63}"
# A bare name must end at its lexical boundary. Explicit braces allow a literal suffix.
REFERENCE = re.compile(r"&(?:\{(" + NAME + r")\}|(" + NAME + r")(?![A-Za-z0-9_]))(?:\(([nep])\))?")
NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")


def syntax_error(line, message):
    return ValueError("line {}: {}".format(line, message))


def comment(line):
    stripped = line.strip()
    return not stripped or stripped.startswith('$') or re.match(r"c(?:[ \t]|$)", stripped, re.I) is not None


def parameter_literal(value):
    """Serialize bounded data, never expression source or native command syntax."""
    if type(value) is str:
        if (len(value) > 4096 or any(c in '";\\&{}' or unicodedata.category(c).startswith('C')
                                     or c in '\u2028\u2029' for c in value)):
            raise ValueError('Native string parameters reject quotes, backslashes, separators, references and controls')
        return '"' + value + '"'
    try:
        if type(value) in (int, float) and math.isfinite(value):
            return repr(value)
    except OverflowError:
        pass
    raise ValueError('Native macro parameters must be finite numbers or bounded literal strings')


def macro_parameters(values):
    if not isinstance(values, dict) or len(values) > 100:
        raise ValueError('Expected at most 100 named native macro parameters')
    for key, value in values.items():
        if not isinstance(key, str) or not re.fullmatch(NAME, key):
            raise ValueError('Invalid native macro parameter name')
        parameter_literal(value)
    return values


def _history_node_argument(prefix, suffix):
    """Only this exact command accepts a node ID followed by the literal /0."""
    return (re.fullmatch(r"[ \t]*genselect[ \t]+node[ \t]+add[ \t]+node[ \t]+", prefix, re.I | re.ASCII)
            and re.fullmatch(r"/0[ \t]*", suffix))


def _distance_node_arguments(line, parameters, defaults, bound_picks):
    """Only measure dist accepts the N prefix on both complete node operands."""
    pair = re.fullmatch(r"[ \t]*(?i:measure[ \t]+dist)[ \t]+N(\S+)[ \t]+N(\S+)[ \t]*", line, re.ASCII)
    if not pair:
        return False
    for token in pair.groups():
        if ref := REFERENCE.fullmatch(token):
            name = ref[1] or ref[2]
            if ref[3] != "n" and (ref[3] is not None or name in bound_picks):
                return False
            value = parameters.get(name, defaults.get(name))
        elif re.fullmatch(r"[1-9][0-9]{0,9}", token):
            value = int(token)
        else:
            return False
        if type(value) is not int or not 1 <= value <= 2_000_000_000:
            return False
    return True


def bind_line(line, values, number):
    if comment(line):
        return line
    if line.count('"') % 2:
        raise syntax_error(number, 'Unbalanced native argument quotes')

    def replace(match):
        value = values[match[1] or match[2]]
        literal = parameter_literal(value)
        prefix, suffix = line[:match.start()], line[match.end():]
        # The recorded node-history command uses an exact ID/0 selector.
        # Treat a slash anywhere else as a possible arithmetic operator.
        if _history_node_argument(prefix, suffix):
            if match[3] not in (None, "n") or type(value) is not int or not 1 <= value <= 2_000_000_000:
                raise syntax_error(number, "Expected a positive node ID in the ID/0 selector")
            return literal
        if type(value) is not str:
            # A literal suffix such as &{node}-R or N&node is supported.
            # Evaluating arithmetic in a compiled cfile would need a parser.
            if prefix.count('"') % 2 == 0 and (
                    re.search(r"(?:^|\s|[\d.)])[+*/^-]$", prefix)
                    or re.match(r"[+*^-](?:[.\d&(+\-])", suffix)
                    or re.match(r"[ \t]*/[ \t]*[.\d&(+\-]", suffix)):
                raise syntax_error(number, "Inline arithmetic expressions are unsupported")
            return literal
        # Data may occupy an argument, never the command verb. A quoted string
        # is inserted without a second pair of quotes only inside source quotes.
        if not re.match(r'^\s*[^\s"&]+\s', prefix):
            raise syntax_error(number, 'String parameters may only bind command arguments')
        if '\\' in line:
            raise syntax_error(number, 'Backslash quoting with string parameters is unsupported; use forward slashes')
        if prefix.count('"') % 2:
            return value
        if (prefix and not prefix[-1].isspace()) or (suffix and not suffix[0].isspace()):
            raise syntax_error(number, 'Unquoted string references must occupy a complete argument')
        return literal

    return REFERENCE.sub(replace, line)


def parse_blocks(code):
    blocks, current, start = {}, None, None
    header = ""
    # str.splitlines() also promotes Unicode separators inside comments to new commands.
    for number, line in enumerate(re.split(r"\r\n?|\n", code), 1):
        if re.search(r"[\v\f\x1c-\x1e\x85\u2028\u2029]", line):
            raise syntax_error(number, "Unsupported line break in native macro. Use CR, LF or CRLF")
        stripped = line.strip()
        if comment(line):
            if current is not None:
                blocks[current]['lines'].append(line)
            continue
        # Parse structural delimiters globally. Check executable syntax only
        # in the explicitly selected block, after resolving its name.
        if (current is None or stripped.startswith("*")) and any(token in line for token in (";", "{{", "}}")):
            raise syntax_error(number, 'Bound native macros require one command per line and native & parameters')
        if re.match(r"\*lsprepost\b", stripped, re.I):
            if blocks or header or not re.fullmatch(r"\*lsprepost\s+macro\s+command\s+file", stripped, re.I):
                raise syntax_error(number, 'Expected one LS-PrePost macro file header before all blocks')
            header = stripped + "\n"
            continue
        begin = re.fullmatch(r"\*macro\s+begin\s+(.+)", stripped, re.I)
        if begin:
            name = begin[1].strip()
            if current is not None or name in blocks or len(name) > 120 or any(c in name for c in '\x00\r\n'):
                raise syntax_error(number, 'Nested, duplicate or invalid native macro block')
            current, start = name, number
            blocks[name] = dict(lines=[], first_line=start, header=header)
        elif re.fullmatch(r"\*macro\s+end", stripped, re.I):
            if current is None:
                raise syntax_error(number, 'Native macro end without begin')
            blocks[current]['last_line'] = number
            current = None
        elif stripped.lower().startswith('*macro') or current is None:
            raise syntax_error(number, 'Unexpected directive or executable text outside a native macro block')
        else:
            blocks[current]['lines'].append(line)
    if current is not None or not blocks:
        raise syntax_error(start or 1, 'Expected complete *macro begin/name/end block(s)')
    return blocks


def compile_macro(code, parameters, macro_name=None, *, bound_picks=()):
    """Bind finite numbers and literal strings to an explicit reviewed cfile."""
    macro_parameters(parameters)
    blocks = parse_blocks(code)
    if macro_name is None:
        if len(blocks) != 1:
            raise ValueError('Multiple native macros: select macro_name explicitly: ' + ', '.join(blocks))
        macro_name = next(iter(blocks))
    if macro_name not in blocks:
        raise ValueError('Unknown native macro_name')
    block, defaults, picks, names, body = blocks[macro_name], {}, {}, set(), []
    saw_command, reference_lines, parameter_lines = False, {}, {}
    for number, line in enumerate(block['lines'], block['first_line'] + 1):
        if comment(line):
            body.append((number, line))
            continue
        stripped = line.strip()
        if any(token in line for token in (";", "{{", "}}")):
            raise syntax_error(number, 'Bound native macros require one command per line and native & parameters')
        if re.match(r"parameter(?:\s|$)", stripped, re.I):
            match = re.fullmatch(r"(?i:parameter)\s+(" + NAME + r")\s+(.+)", stripped)
            if not match or saw_command:
                raise syntax_error(number, 'Native macro defaults must be literals before commands; expressions/reassignment need explicit native review')
            key, raw = match[1], match[2]
            if key in defaults:
                raise syntax_error(number, 'Duplicate native parameter default: ' + key)
            try:
                if NUMBER.fullmatch(raw):
                    value = parse_numeric_default(raw)
                elif re.fullmatch(r'"[^"]*"', raw):
                    value = raw[1:-1]
                else:
                    raise ValueError('Native defaults require literal numbers or double-quoted strings; expressions are unsupported')
                parameter_literal(value)
            except ValueError as exc:
                raise syntax_error(number, str(exc)) from exc
            defaults[key] = value
            parameter_lines[key] = number
            names.add(key)
            continue
        if re.match(r'openc?\s+macro(?:\s|$)', stripped, re.I):
            raise syntax_error(number, 'Loading a nested native macro is unsupported')
        if re.match(r'(?:interactive|pause)(?:\s|$)', stripped, re.I):
            raise syntax_error(number, 'Interactive native macro requires a pause/resume controller; not a bound cfile')
        saw_command = True
        for match in REFERENCE.finditer(line):
            if match.end() < len(line) and line[match.end()] == '(':
                raise syntax_error(number, 'Unsupported native pick suffix')
            key, pick = match[1] or match[2], match[3]
            if key in bound_picks and not (
                    pick == "n" and _distance_node_arguments(line, parameters, defaults, bound_picks)):
                prefix, suffix = line[:match.start()], line[match.end():]
                node_slot = pick == "n" and _history_node_argument(prefix, suffix)
                if (not prefix.strip() or not prefix[-1].isspace() or prefix.count('"') % 2
                        or suffix and not suffix[0].isspace() and not node_slot):
                    raise syntax_error(number, 'Selector IDs must occupy complete unquoted arguments')
            reference_lines.setdefault(key, number)
            names.add(key)
            if pick:
                if key in picks and picks[key] != pick:
                    raise syntax_error(number, 'Conflicting native pick domains: ' + key)
                picks[key] = pick
        if '&' in REFERENCE.sub('', line):
            raise syntax_error(number, 'Unsupported native parameter reference syntax')
        body.append((number, line))
    if len(names) > 100 or not saw_command:
        raise syntax_error(block['first_line'], 'Native macro requires commands and at most 100 parameters')
    if parameters.keys() - names:
        raise ValueError('Unknown native macro parameters: ' + ', '.join(sorted(parameters.keys()-names)))
    values = {**defaults, **parameters}
    missing = names - values.keys()
    if missing:
        raise syntax_error(min(reference_lines[key] for key in missing), 'Missing native macro parameters/picks: ' + ', '.join(sorted(missing)))
    for key in picks:
        if type(values[key]) is not int or not 1 <= values[key] <= 2_000_000_000:
            raise syntax_error(reference_lines[key], 'Picked node/element/part parameters require positive integer user IDs up to 2000000000: ' + key)
    # Native Macro/Exec sets parameters before dispatching its resolved commands.
    # Retain those definitions for explicitly declared child cfiles as well.
    definitions = ''.join('parameter ' + key + ' ' + parameter_literal(value) + '\n' for key, value in sorted(values.items()))
    commands = definitions + '\n'.join(bind_line(line, values, number) for number, line in body) + '\n'
    native = block['header'] + '*macro begin ' + macro_name + '\n'
    native += definitions
    native += '\n'.join(line for _, line in body) + '\n*macro end\n'
    source_lines = [parameter_lines.get(key) or reference_lines[key] for key in sorted(values)]
    source_lines.extend(number for number, _ in body)
    metadata = dict(name=macro_name, available_macros=list(blocks), parameters=values, source_lines=source_lines,
                    pick_domains={key:dict(n='node', e='element', p='part')[value] for key, value in picks.items()},
                    first_line=block['first_line'], last_line=block['last_line'],
                    scope='Literal string/numeric native macro binding to cfile; user IDs are not existence-checked; no native Macro/Exec, interactive pick, toolbar, shortcut or pause/resume certification')
    return commands, native, metadata
