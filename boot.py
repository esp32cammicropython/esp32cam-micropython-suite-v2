# Runs before everything else. Keep it small and self-contained: browser
# updates never replace it, and it is what undoes a broken update.
import os


def _exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _remove(path):
    try:
        names = os.listdir(path)
    except OSError:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    for name in names:
        _remove(path + "/" + name)
    os.rmdir(path)


def check_update(root=""):
    """
    Returns "none", "trial" (first start of new code) or "restored".
    The marker is "0" after a complete swap; "1" means the swap was cut short
    or the new code already had its chance.
    """
    marker = root + "/update/pending"
    try:
        with open(marker) as handle:
            attempts = int(handle.read() or 0)
    except (OSError, ValueError):
        return "none"
    if attempts < 1:
        with open(marker, "w") as handle:
            handle.write("1")
        return "trial"
    for part, name in (("apps", "apps"), ("lib/esp32cam", "esp32cam")):
        old, live = root + "/update/old/" + name, root + "/" + part
        if _exists(old):
            _remove(live)
            os.rename(old, live)
        elif _exists(root + "/update/fresh_" + name):
            _remove(live)  # there was nothing before (code was in firmware)
    with open(root + "/update/restored", "w") as handle:
        handle.write("1")
    os.remove(marker)
    return "restored"


if __name__ == "__main__":
    if check_update() == "trial":
        # If the new code hangs or stops at the prompt, this restarts the
        # board and the next boot restores the old code.
        import machine
        machine.WDT(timeout=120000)
