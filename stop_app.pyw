"""Stop running Tapo Visor PC server and go2rtc processes cleanly."""

from __future__ import annotations

import subprocess


def main() -> None:
    creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    ps_cmd = (
        "Get-Process -Name 'go2rtc_windows_amd64' -ErrorAction SilentlyContinue | "
        "Stop-Process -Force -ErrorAction SilentlyContinue; "
        "Get-CimInstance Win32_Process | "
        "Where-Object { ($_.Name -like 'python*') -and ($_.CommandLine -like '*server.py*') } | "
        "ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", ps_cmd],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=creation_flags,
    )


if __name__ == "__main__":
    main()
