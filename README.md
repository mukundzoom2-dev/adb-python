# adb-python

An interactive ADB client for Android devices, designed for use from
[a-Shell](https://apps.apple.com/app/a-shell/id1473805438), [Termux](https://f-droid.org/packages/com.termux/), or any terminal emulator that supports python. It connects to a
device over TCP and provides a prompt for running shell commands, transferring
files, installing APKs, and capturing the screen.

## Requirements

- Python 3
- A device with ADB over TCP enabled and reachable on the same network
- `adb-shell`, installed automatically the first time the script runs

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

After connecting, enter device shell commands at the prompt:

```text
device-name:/sdcard> getprop ro.build.version.release
device-name:/sdcard> pm list packages
```

Commands run from `/sdcard` by default. `cd` changes the device working
directory, which is remembered between commands. The client adds common system
binary directories to `PATH`.

| Input | Action |
| --- | --- |
| `command` | Run a command on the device |
| `shell command` | Run a device command with an explicit `shell` prefix |
| `!command` | Run a command in the local environment, such as `!ls` |
| `cd <dir>` | Change the device working directory |
| `!cd <dir>` or `lcd <dir>` | Change the local working directory |
| `command > file` | Save device command output to a local file |
| `command >> file` | Append device command output to a local file |
| `device-command \| local-command` | Pipe device output to a local command |
| `write <file>` | Write local text to a file; finish with a line containing `.` |
| `write -a <file>` | Append local text to a file |
| `push <local> <remote>` | Copy a local file to the device |
| `pull <remote> <local>` | Copy a device file to the local environment |
| `install <file.apk>` | Push an APK to the device and run `pm install -r` |
| `screenshot [name.png]` | Capture the device screen |
| `record [seconds] [name.mp4]` | Record the screen (10 seconds by default; 1–180 seconds) |
| `reconnect` | Reconnect to the device |
| `help` | Show the built-in command summary |
| `exit` or `quit` | Leave the client |

Quote file paths that contain spaces, for example:

```text
push "My Files/app.apk" /sdcard/Download/
install "My Files/app.apk"
```

File transfers are sent in chunks through the device shell and checked by
size, and by MD5 when `md5sum` is available on the device. Screenshots and
recordings are saved in the local working directory.

## Android settings

Commands such as `settings put secure ...` are sent to the device shell as
ordinary commands; the client does not grant Android permissions or bypass
device policies. For example, enabling an accessibility service generally
involves both its component name and the master accessibility switch:

```sh
settings put secure enabled_accessibility_services package.name/.ServiceName
settings put secure accessibility_enabled 1
```

The service must be declared by the installed app as an accessibility
service. Android or the device manufacturer may also restrict activation;
check the values with `settings get secure` and consult the device's Android
version and policy when a setting does not persist.

## License

Licensed under the Apache License, Version 2.0. See [LICENSE](LICENSE).
