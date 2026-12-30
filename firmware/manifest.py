# Freezes the suite into the camera firmware, so one flash installs everything.
# Files later copied or updated onto the filesystem take priority.
include("$(PORT_DIR)/boards/manifest.py")
module("acamera.py", base_path=".")  # copied here by the build workflow
module("boot.py", base_path="..")
module("main.py", base_path="..")
package("apps", base_path="..")
package("esp32cam", base_path="../lib")
