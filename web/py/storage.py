# storage (emulated). "/" is CIRCUITPY, "/sd" is the SD card image that
# ships with the app. Both are writable by code (as after
# storage.remount("/", False) in boot.py).
from _cp import HW

_mounts = {}


class VfsFat:
    def __init__(self, block_device):
        self._dev = block_device
        self.label = "CIRCUITPY"
        self.readonly = False

    def mkfs(self):
        raise OSError(30)

    def statvfs(self, path):
        return (512, 512, 4000000, 2000000, 2000000, 0, 0, 0, 0, 255)


def mount(filesystem, mount_path, *, readonly=False):
    if not mount_path.startswith("/"):
        raise ValueError("Mount path must start with /")
    if mount_path in _mounts:
        raise OSError(1)
    _mounts[mount_path] = filesystem
    HW.fs_op("mount", mount_path, None)


def umount(mount):
    if isinstance(mount, str):
        _mounts.pop(mount, None)
    else:
        for k, v in list(_mounts.items()):
            if v is mount:
                del _mounts[k]


def remount(mount_path, readonly=False, *, disable_concurrent_write_protection=False):
    pass


def getmount(mount_path):
    if mount_path == "/":
        return VfsFat(None)
    if mount_path in _mounts:
        return _mounts[mount_path]
    raise OSError(22)


def erase_filesystem(extended=None):
    raise OSError(1)


def disable_usb_drive():
    pass


def enable_usb_drive():
    pass
