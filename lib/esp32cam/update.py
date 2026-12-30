"""
Install a new version uploaded from the browser. The running code is kept in
/update/old; boot.py puts it back if the new one does not start.

Copyright (C) 2026 ESP32-CAM Suite Contributors
License: GPL-3.0-or-later
"""
import json
import os

PARTS = (("apps", "apps"), ("lib/esp32cam", "esp32cam"))
REQUIRED = ("apps/launcher.py", "apps/web_app.py", "lib/esp32cam/__init__.py",
            "lib/esp32cam/httpd.py", "lib/esp32cam/update.py")


def exists(path):
    try:
        os.stat(path)
        return True
    except OSError:
        return False


def _makedirs(path):
    current = "" if path.startswith("/") else "."
    for part in path.split("/"):
        if part:
            current += "/" + part
            if not exists(current):
                os.mkdir(current)


def remove_tree(path):
    try:
        names = os.listdir(path)
    except OSError:
        try:
            os.remove(path)
        except OSError:
            pass
        return
    for name in names:
        remove_tree(path + "/" + name)
    os.rmdir(path)


def allowed(path):
    """Only Python files of the application itself can be replaced."""
    return (path.endswith(".py") and ".." not in path and "\\" not in path
            and "//" not in path and len(path) < 80
            and (path.startswith("apps/") or path.startswith("lib/esp32cam/")))


def begin(root=""):
    remove_tree(root + "/update/new")
    _makedirs(root + "/update/new")


def add_file(path, data, root=""):
    if not allowed(path):
        raise ValueError("Not an application file: %s" % path)
    target = root + "/update/new/" + path
    _makedirs(target.rsplit("/", 1)[0])
    with open(target, "wb") as handle:
        handle.write(data)


def apply(root=""):
    """Swap the uploaded files in. The caller restarts the board."""
    new, old = root + "/update/new/", root + "/update/old"
    missing = [p for p in REQUIRED if not exists(new + p)]
    if missing:
        raise ValueError("Upload is incomplete: %s" % missing[0])
    remove_tree(old)
    _makedirs(old)
    _makedirs(root + "/lib")
    remove_tree(root + "/update/restored")
    for part, name in PARTS:
        remove_tree(root + "/update/fresh_" + name)
        if not exists(root + "/" + part):
            _write(root + "/update/fresh_" + name, 1)
    # "1" until the swap is complete, so a power cut in between is undone.
    _write(root + "/update/pending", 1)
    for part, name in PARTS:
        if exists(root + "/" + part):
            os.rename(root + "/" + part, old + "/" + name)
        os.rename(new + part, root + "/" + part)
    _write(root + "/update/pending", 0)


def _write(path, value):
    with open(path, "w") as handle:
        json.dump(value, handle)


def pending(root=""):
    return exists(root + "/update/pending")


def was_rolled_back(root=""):
    return exists(root + "/update/restored")


def confirm(root=""):
    """The new code is up: keep it."""
    try:
        os.remove(root + "/update/pending")
    except OSError:
        pass
