# Minimal CircuitPython-style traceback formatting (avoids the heavy
# CPython traceback module shipped with Brython).
import sys


def _frames(tb):
    out = []
    while tb is not None:
        try:
            f = tb.tb_frame
            co = f.f_code
            fn = co.co_filename
            if isinstance(fn, str):
                i = fn.find("/c/")
                if i >= 0:
                    fn = fn[i + 2:]
                elif "/py/" in fn:
                    fn = None
            out.append((fn, tb.tb_lineno, co.co_name))
        except Exception:
            pass
        tb = tb.tb_next
    return out


def format_exception(exc, value=None, tb=None, limit=None, chain=True):
    if value is None and isinstance(exc, BaseException):
        value = exc
        tb = exc.__traceback__
    elif value is not None and tb is None:
        tb = getattr(value, "__traceback__", None)
    lines = ["Traceback (most recent call last):\n"]
    fr = [f for f in _frames(tb) if f[0] is not None and "brython" not in str(f[0]).lower()
          and not str(f[0]).startswith("worker.js")]
    if limit is not None:
        fr = fr[-limit:] if limit >= 0 else fr[:-limit]
    for fn, ln, name in fr:
        lines.append('  File "%s", line %d, in %s\n' % (fn, ln, name))
    msg = str(value)
    name = type(value).__name__
    lines.append("%s: %s\n" % (name, msg) if msg else "%s\n" % name)
    return lines


def print_exception(exc, value=None, tb=None, limit=None, file=None, chain=True):
    s = "".join(format_exception(exc, value, tb, limit, chain))
    if file is None:
        sys.stdout.write(s)
    else:
        file.write(s)


def format_exc(limit=None, chain=True):
    e = sys.exc_info()[1]
    return "".join(format_exception(e, limit=limit))


def print_exc(limit=None, file=None, chain=True):
    e = sys.exc_info()[1]
    print_exception(e, limit=limit, file=file)


def format_exception_only(exc, value=None):
    if value is None:
        value = exc
    msg = str(value)
    name = type(value).__name__
    return ["%s: %s\n" % (name, msg) if msg else "%s\n" % name]


def extract_tb(tb, limit=None):
    return [f for f in _frames(tb) if f[0] is not None]


def format_list(lst):
    return ['  File "%s", line %d, in %s\n' % (f[0], f[1], f[2]) for f in lst]


def print_stack(f=None, limit=None, file=None):
    pass


def format_stack(f=None, limit=None):
    return []


def extract_stack(f=None, limit=None):
    return []


def print_tb(tb, limit=None, file=None):
    s = "".join(format_list(extract_tb(tb, limit)))
    (file or sys.stdout).write(s)
