def const(x):
    return x


def native(f):
    return f


def viper(f):
    return f


def asm_thumb(f):
    return f


def opt_level(*a):
    return 0


def mem_info(*a):
    pass


def qstr_info(*a):
    pass


def stack_use():
    return 1024


def heap_lock():
    pass


def heap_unlock():
    pass


def alloc_emergency_exception_buf(n):
    pass


def kbd_intr(c):
    pass


def schedule(f, arg):
    f(arg)
