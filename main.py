# Kept tiny on purpose: all the logic is in apps/launcher.py, which updates
# can replace.
import sys

sys.path.insert(0, "/lib")  # updated files take priority over frozen ones

from apps.launcher import main  # noqa: E402

main()
