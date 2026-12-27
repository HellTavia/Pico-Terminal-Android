# supervisor (emulated)
from _cp import HW


class _Runtime:
    def __init__(self):
        self.autoreload = True
        self.ble_workflow = False
        self.next_stack_limit = 8192

    @property
    def serial_connected(self):
        return False

    @property
    def serial_bytes_available(self):
        return 0

    @property
    def usb_connected(self):
        return False

    @property
    def run_reason(self):
        return RunReason.STARTUP if HW.hard else RunReason.SUPERVISOR_RELOAD

    @property
    def safe_mode_reason(self):
        return SafeModeReason.NONE


class RunReason:
    STARTUP = "STARTUP"
    AUTO_RELOAD = "AUTO_RELOAD"
    SUPERVISOR_RELOAD = "SUPERVISOR_RELOAD"
    REPL_RELOAD = "REPL_RELOAD"


class SafeModeReason:
    NONE = "NONE"


runtime = _Runtime()


class _StatusBar:
    def __init__(self):
        self.console = True
        self.display = True


status_bar = _StatusBar()


def reload():
    HW.reset(False)
    while True:
        HW.sleep(1000)


def ticks_ms():
    return int(HW.ticks_ms())


def set_next_code_file(filename, *, reload_on_success=False, reload_on_error=False,
                       sticky_on_success=False, sticky_on_error=False, sticky_on_reload=False):
    pass


def set_next_stack_limit(size):
    pass


def set_rgb_status_brightness(brightness):
    pass


def disable_autoreload():
    runtime.autoreload = False


def enable_autoreload():
    runtime.autoreload = True


def reset_terminal(x_pixels, y_pixels):
    pass


def get_previous_traceback():
    return None


def set_usb_identification(manufacturer=None, product=None, vid=-1, pid=-1):
    pass
