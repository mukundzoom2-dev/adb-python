# adb-python

An lightweight ADB client, designed for use from
[a-Shell](https://apps.apple.com/app/a-shell/id1473805438), [Termux](https://f-droid.org/packages/com.termux/), or any terminal emulator that supports python but not raw `adb server`. It connects to a
device over TCP and provides a prompt for running shell commands, transferring
files, installing APKs, and capturing the screen.


## 🚨WARNING🚨

DO NOT NAME THIS FILE `adb_shell.py` AS IT WILL SHADOW THE `adb-shell` LIBRARY AND WILL NOT WORK.

## Requirements

- Python 3
- A device with ADB over TCP enabled and reachable on the same network
- `adb-shell` module, installed automatically the first time the script runs

The script uses the pure-Python `adb-shell` library; the `adb` command-line
program is not needed to use it. It does use `adb` during initial setup if
you enable TCP debugging from a computer over USB.

## Setup

1. Enable ADB debugging on the Android device and make sure it is reachable
   over your network.
2. If the device requires it, connect over USB from a computer and run
   `adb tcpip 5555` to enable the traditional ADB TCP port.
3. Copy `adbtool.py` to your Python environment and run:

   ```sh
   python3 adbtool.py [DEVICE_IP] [PORT]
   ```

   The port defaults to `5555`. If no IP is supplied, the script prompts for
   one. It remembers the IP for the current date in `.adb_ip`; pass an IP
   explicitly to connect to a different device.
4. Accept the ADB authorization prompt on the device when it appears.

The script creates an ADB key pair (`adbkey` and `adbkey.pub`) in its current
working directory on first connection. Keep the private `adbkey` file
private; it authorizes ADB access to devices that have trusted it.

This client expects a traditional ADB-over-TCP endpoint. Android's wireless
debugging pairing flow may use a different, temporary port and is not the same
as connecting to port `5555`.

## Using the prompt

Commands run from `/sdcard` by default. `cd` changes the device working
directory, which is remembered between commands. The client adds common system
binary directories to `PATH`.

| Input | Action |
| --- | --- |
| `command` | Runs a command on the device |
| `shell command` | Runs a device command with an explicit `shell` prefix |
| `!command` | Runs a command in the local environment, such as `!ls` |
| `cd <dir>` | Changes the device working directory |
| `!cd <dir>` or `lcd <dir>` | Changes the local working directory |
| `command > file` | Saves device command output to a local file |
| `command >> file` | Appends device command output to a local file |
| `device-command \| local-command` | Pipes device output to a local command |
| `write <file>` | Writes local text to a file; finish with a line containing `.` |
| `write -a <file>` | Appends local text to a file |
| `push <local> <remote>` | Copies a local file to the device |
| `pull <remote> <local>` | Copies a device file to the local environment |
| `install <file.apk>` | Pushes an APK to the device and runs `pm install -r` |
| `screenshot [name.png]` | Captures the device screen |
| `record [seconds] [name.mp4]` | Records the screen (10 seconds by default; 1–180 seconds) |
| `run <file>` | Shows the commands in a local file, asks once, then runs them; `#` lines are skipped |
| `run -s <file>` | Same, but asks before every line (`y` run, `n` skip, `q` stop) |
| `reconnect` | Reconnects to the device |
| `help` | Shows the built-in command summary |
| `exit` or `quit` | Leaves the client |

Quote file paths that contain spaces, for example:

```text
push "My Files/app.apk" /sdcard/Download/
               or
install "My Files/app.apk"
```

File transfers are sent in chunks through the device shell and checked by
size, and by MD5 when `md5sum` is available on the device. Screenshots and
recordings are saved in the local working directory.

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).
