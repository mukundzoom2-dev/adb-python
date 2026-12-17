"""Interactive ADB client for a-Shell (pure Python, needs: pip install adb-shell).

Usage:  python3 adbtool.py [TV_IP] [PORT]

At the adb> prompt:
  <command>               run on the device (PATH is set for you)
  !<command>              run in a-Shell instead, e.g. !ls  !cat file.txt  !pico notes.txt
  cd <dir>                change the folder on the device (kept between commands)
  !cd <dir>               change the local a-Shell folder (also: lcd <dir>)
  <command> > file        run on the device, save the output to a local file
  <command> >> file       same, but append
  <command> | <local cmd> run on the device, pipe the output into a local command,
                          e.g.  pm list packages | grep google
  write <file>            type text into a local file, end with a single '.' line
  write -a <file>         same, but append ('.cancel' aborts)
  push <local> <remote>   copy a file to the device in small pieces through the shell,
                          then check size and MD5 (a remote folder or relative name
                          is handled for you)
  pull <remote> <local>   copy a file from the device (in small pieces through the shell, with a
                          size and MD5 check, like push)
  screenshot [name]       take a picture of the TV screen and save it here as a PNG
                          (default name: tv-YYYYMMDD-HHMMSS.png; alias: shot)
  record [seconds] [name] record the TV screen as an MP4 (default 10 seconds, at most 180)
                          and save it here, e.g.  record 20 demo.mp4
  install <local.apk>     push the APK to /data/local/tmp and run pm install -r
                          (paths with spaces: put them in "quotes")
  run <file>              show the commands in a local file, ask once, then run them
  run -s <file>           same, but ask before every line (y = run, n = skip, q = stop)
                          (blank lines and lines starting with # are skipped)
  reconnect               reconnect to the device
  help                    show this text
  exit / quit             leave

Do not name this file adb_shell.py: it would shadow the adb-shell library.
"""
import base64
import datetime
import hashlib
import os
import posixpath
import shlex
import sys
import tempfile


def ensure_deps():
    """Install adb-shell (and its pure-Python deps) on first run if missing."""
    if os.path.basename(__file__) == 'adb_shell.py':
        print('Rename this file: adb_shell.py shadows the adb-shell library.')
        print('Example: mv adb_shell.py adbtool.py')
        sys.exit(1)
    try:
        import adb_shell.adb_device  # noqa: F401
        return
    except ImportError:
        pass
    print('Installing adb-shell (first run only)...')
    os.system('pip install adb-shell')
    import importlib
    import site
    importlib.invalidate_caches()
    try:
        user_site = site.getusersitepackages()
        if user_site not in sys.path:
            sys.path.append(user_site)
    except Exception:
        pass
    try:
        import adb_shell.adb_device  # noqa: F401,F811
    except ImportError:
        print('Install did not finish. Run "pip install adb-shell" yourself,')
        print('then restart your terminal and run this again.')
        sys.exit(1)


ensure_deps()

from adb_shell.adb_device import AdbDeviceTcp  # noqa: E402
from adb_shell.auth.keygen import keygen  # noqa: E402
from adb_shell.auth.sign_pythonrsa import PythonRSASigner  # noqa: E402

CONF = '.adb_ip'
KEY = 'adbkey'
INTERACTIVE = {'pico', 'nano', 'vim', 'vi', 'ex', 'ed', 'less', 'more', 'man',
               'top', 'ssh', 'python', 'python3', 'lua', 'jsc', 'sh', 'dash', 'bash'}
PATH_FIX = 'export PATH=/system/bin:/system/xbin:/vendor/bin:$PATH; '


def get_target():
    ip = sys.argv[1] if len(sys.argv) > 1 else None
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 5555
    today = datetime.date.today().isoformat()
    if not ip and os.path.exists(CONF):
        try:
            saved_ip, saved_day = open(CONF).read().strip().split('|')
            if saved_day == today:
                ip = saved_ip
            else:
                print('Saved IP is from an earlier day, so please enter it again.')
        except ValueError:
            pass  # old or damaged file: ask again
    if not ip:
        ip = input('Enter your device IP: ').strip()
    with open(CONF, 'w') as f:
        f.write(f'{ip}|{today}')
    return ip, port


def load_signer():
    if not os.path.exists(KEY):
        keygen(KEY)
    return PythonRSASigner(open(KEY + '.pub').read(), open(KEY).read())


def connect(ip, port, signer):
    d = AdbDeviceTcp(ip, port, default_transport_timeout_s=15.0)
    print(f'Connecting to {ip}:{port} (accept the prompt on the device)...')
    d.connect(rsa_keys=[signer], auth_timeout_s=30)
    print('Connected.')
    return d


def get_prop(d, name):
    try:
        return d.shell(PATH_FIX + f'getprop {name}').strip()
    except Exception:
        return ''


def device_info(d):
    """Print device details and return the codename used in the prompt."""
    name = ''
    for prop in ('ro.product.device', 'ro.build.product', 'ro.product.name'):
        name = get_prop(d, prop)
        if name:
            break
    model = get_prop(d, 'ro.product.model')
    release = get_prop(d, 'ro.build.version.release')
    build = get_prop(d, 'ro.build.display.id')
    print(f'Device:  {name or "unknown"}' + (f'  ({model})' if model else ''))
    if release:
        print(f'Android: {release}')
    if build:
        print(f'Build:   {build}')
    return name or 'adb'


def run_local(cmd):
    """Run a command in a-Shell's own shell."""
    cmd = cmd.strip()
    if not cmd:
        return
    first = cmd.split()[0]
    if first in INTERACTIVE:
        print(f"'{first}' needs the full terminal and freezes inside this tool.")
        print('Type exit, run it at the local prompt, then start this tool again.')
        return
    if cmd == 'cd' or cmd.startswith('cd '):
        target = cmd[2:].strip() or os.path.expanduser('~')
        os.chdir(os.path.expanduser(target))
        print(os.getcwd())
        return
    os.system(cmd)


def write_file(parts):
    """write [-a] <file>: type lines, finish with a single '.' on its own line."""
    append = len(parts) >= 3 and parts[1] == '-a'
    fname = parts[2] if append else (parts[1] if len(parts) >= 2 else '')
    if not fname:
        print('Usage: write [-a] <file>   (-a appends)')
        return
    fname = os.path.expanduser(fname)
    print(f"Type text for {fname}. A single '.' on its own line saves; '.cancel' aborts.")
    lines = []
    while True:
        try:
            ln = input('| ')
        except (EOFError, KeyboardInterrupt):
            print('\nCancelled.')
            return
        if ln == '.':
            break
        if ln == '.cancel':
            print('Cancelled.')
            return
        lines.append(ln)
    with open(fname, 'a' if append else 'w') as f:
        f.write('\n'.join(lines) + ('\n' if lines else ''))
    print(f'Saved {len(lines)} line(s) to {fname}')


CWD = '/sdcard'  # device working directory; every command runs from here


def device_shell(d, cmd):
    return d.shell(PATH_FIX + f'cd {shlex.quote(CWD)} 2>/dev/null; ' + cmd,
                   read_timeout_s=60.0)


def device_cd(d, target):
    """cd on the device. Each adb shell call is a fresh shell, so we remember the folder."""
    global CWD
    target = target.strip() or '/sdcard'
    marker = '@@CWD@@'
    out = d.shell(PATH_FIX + f'cd {shlex.quote(CWD)} 2>/dev/null; '
                  f'cd {shlex.quote(target)} && echo "{marker}$PWD"').strip()
    for ln in out.splitlines():
        if ln.startswith(marker):
            CWD = ln[len(marker):]
            return
    print(out or f'cd: {target}: failed')


def remote_path(p):
    """Turn a device path into an absolute one (relative names use the device folder)."""
    p = p.strip()
    trailing = p.endswith('/') and p != '/'
    if not p.startswith('/'):
        p = posixpath.join(CWD, p)
    p = posixpath.normpath(p)
    return p + '/' if trailing else p


def device_size(d, path):
    q = shlex.quote(path)
    return d.shell(PATH_FIX + f'stat -c %s {q} 2>/dev/null || wc -c < {q} 2>/dev/null').strip()


def push_file(d, local, remote):
    """Push one file through the shell in base64 chunks and verify it with MD5.

    The normal adb 'sync' push times out on this TV, so this avoids it.
    Returns the remote path, or None on a problem."""
    local = os.path.abspath(os.path.expanduser(local))
    if not os.path.isfile(local):
        print(f'Local file not found: {local}')
        print('Tip: type  !ls  to see the files in the local a-Shell folder.')
        return None
    with open(local, 'rb') as f:
        data = f.read()
    size = len(data)
    want_dir = remote.strip().endswith('/')
    remote = remote_path(remote).rstrip('/') or '/'
    is_dir = d.shell(PATH_FIX + f'[ -d {shlex.quote(remote)} ] && echo yes').strip() == 'yes'
    if want_dir or is_dir:
        remote = posixpath.join(remote, os.path.basename(local))
    q = shlex.quote(remote)
    print(f'Pushing {local} ({size} bytes) to {remote} ...')
    out = d.shell(PATH_FIX + f': > {q}', read_timeout_s=30.0).strip()
    if out:
        print('Cannot write there:', out)
        return None
    chunk = 24000  # raw bytes per command (32000 base64 characters)
    next_mark = 25
    for off in range(0, size, chunk):
        b64 = base64.b64encode(data[off:off + chunk]).decode()
        out = d.shell(PATH_FIX + f'echo {b64} | base64 -d >> {q}', read_timeout_s=60.0).strip()
        if out:
            print('The device reported:', out)
            return None
        pct = min(off + chunk, size) * 100 // size
        if pct >= next_mark:
            print(f'  {pct}%')
            next_mark = (pct // 25 + 1) * 25
    got = device_size(d, remote)
    if got != str(size):
        print(f'Size check FAILED: the device shows "{got}", expected {size} bytes.')
        return None
    parts = d.shell(PATH_FIX + f'md5sum {q} 2>/dev/null').split()
    if parts and parts[0] == hashlib.md5(data).hexdigest():
        print(f'Pushed. Size and MD5 match ({size} bytes).')
    elif parts:
        print('MD5 check FAILED: the copy on the device differs from the file. Run the push again.')
        return None
    else:
        print(f'Pushed. Size matches ({size} bytes); md5sum is not available on the device.')
    return remote


def pull_file(d, remote, local):
    """Copy a file from the device through the shell (base64 pieces), then check size and MD5."""
    remote = remote_path(remote)
    local = os.path.abspath(os.path.expanduser(local))
    if os.path.isdir(local):
        local = os.path.join(local, posixpath.basename(remote))
    q = shlex.quote(remote)
    got = device_size(d, remote)
    if not got.isdigit():
        print(f'Not found on the device: {remote}')
        return None
    size = int(got)
    print(f'Pulling {remote} ({size} bytes) to {local} ...')
    chunk = 24000  # raw bytes per command
    data = bytearray()
    next_mark = 25
    for i in range((size + chunk - 1) // chunk):
        out = d.shell(PATH_FIX + f'dd if={q} bs={chunk} skip={i} count=1 2>/dev/null | base64',
                      read_timeout_s=60.0)
        piece = base64.b64decode(''.join(out.split()))
        if not piece:
            print('The device sent nothing for part of the file. Try again.')
            return None
        data += piece
        pct = min(len(data), size) * 100 // max(1, size)
        if pct >= next_mark:
            print(f'  {pct}%')
            next_mark = (pct // 25 + 1) * 25
    if len(data) != size:
        print(f'Size check FAILED: got {len(data)} bytes, the device has {size}.')
        return None
    parts = d.shell(PATH_FIX + f'md5sum {q} 2>/dev/null').split()
    if parts and parts[0] != hashlib.md5(bytes(data)).hexdigest():
        print('MD5 check FAILED: the copy differs from the file on the device. Run it again.')
        return None
    with open(local, 'wb') as f:
        f.write(data)
    print(f'Saved {local} ({size} bytes).' + ('' if parts else ' (md5sum is not available on the device.)'))
    return local


def screenshot_file(d, name=None):
    """Take a picture of the TV screen and save it as a PNG in the local folder."""
    local = name or 'tv-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + '.png'
    remote = '/data/local/tmp/_shot.png'
    out = d.shell(PATH_FIX + f'screencap -p {remote}', read_timeout_s=30.0).strip()
    if out:
        print(out)
    result = pull_file(d, remote, local)
    d.shell(PATH_FIX + f'rm -f {remote}')
    if result:
        print('If the picture is black, the app on the screen blocks screenshots (Netflix does).')
    return result


def record_file(d, seconds=10, name=None, size='1280x720', bitrate=6000000):
    """Record the TV screen for a few seconds and save it as an MP4 in the local folder."""
    seconds = max(1, min(180, int(seconds)))
    local = name or 'tv-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S') + '.mp4'
    remote = '/data/local/tmp/_rec.mp4'
    print(f'Recording the TV screen for {seconds} seconds ...')
    cmd = PATH_FIX + f'screenrecord --time-limit {seconds} --size {size} --bit-rate {bitrate} {remote}'
    wait = seconds + 60.0
    try:
        out = d.shell(cmd, transport_timeout_s=wait, read_timeout_s=wait)
    except TypeError:  # older adb-shell without that option
        out = d.shell(cmd, read_timeout_s=wait)
    if out.strip():
        print(out.strip())
    result = pull_file(d, remote, local)
    d.shell(PATH_FIX + f'rm -f {remote}')
    return result


def do_transfer(d, args):
    """push / pull / install / screenshot / record. Raises on connection errors so main() can retry."""
    cmd = args[0]
    if cmd == 'push':
        if len(args) != 3:
            print('Usage: push <local> <remote>   (quote paths that contain spaces)')
            return
        return push_file(d, args[1], args[2])
    elif cmd == 'pull':
        if len(args) != 3:
            print('Usage: pull <remote> <local>   (quote paths that contain spaces)')
            return
        return pull_file(d, args[1], args[2])
    elif cmd == 'install':
        if len(args) != 2:
            print('Usage: install <local.apk>   (quote paths that contain spaces)')
            return
        remote = '/data/local/tmp/_install.apk'
        if not push_file(d, args[1], remote):
            print('Install skipped because the push did not work.')
            return
        out = device_shell(d, f'pm install -r {remote}')
        print(out)
        d.shell(PATH_FIX + f'rm {remote}')
        return 'Success' in out
    elif cmd in ('screenshot', 'shot'):
        if len(args) > 2:
            print('Usage: screenshot [name.png]')
            return
        return screenshot_file(d, args[1] if len(args) == 2 else None)
    elif cmd == 'record':
        rest = args[1:]
        seconds = 10
        if rest and rest[0].isdigit():
            seconds = int(rest.pop(0))
        if len(rest) > 1:
            print('Usage: record [seconds] [name.mp4]')
            return
        return record_file(d, seconds, rest[0] if rest else None)


def split_redirect(line):
    """Return (command, mode, filename) for '>' or '>>' outside of quotes."""
    in_q = None
    for i, ch in enumerate(line):
        if ch in ('"', "'"):
            in_q = None if in_q == ch else (in_q or ch)
        elif ch == '>' and not in_q:
            if line[i:i + 2] == '>>':
                return line[:i].strip(), 'a', line[i + 2:].strip()
            return line[:i].strip(), 'w', line[i + 1:].strip()
    return line, None, None


def split_pipe(line):
    """Return (device_cmd, local_cmd) split at the first '|' outside quotes."""
    in_q = None
    for i, ch in enumerate(line):
        if ch in ('"', "'"):
            in_q = None if in_q == ch else (in_q or ch)
        elif ch == '|' and not in_q:
            return line[:i].strip(), line[i + 1:].strip()
    return line, None


def load_script(line):
    """run [-s] <file>: return the lines to run and the step flag ([] = nothing to run)."""
    try:
        args = shlex.split(line)[1:]
    except ValueError as e:
        print('Quote problem:', e)
        return [], False
    step = bool(args) and args[0] == '-s'
    if step:
        args = args[1:]
    if len(args) != 1:
        print('Usage: run [-s] <file>   (-s asks before every line)')
        return [], False
    try:
        with open(os.path.expanduser(args[0]), encoding='utf-8-sig') as f:
            text = f.read()
    except (OSError, UnicodeError) as e:
        print('Cannot read the file:', e)
        return [], False
    lines = [ln.strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln and not ln.startswith('#')]
    if not lines:
        print('No commands in that file.')
        return [], False
    for ln in lines:
        if ln.split()[0] in ('run', 'write'):
            print(f'"{ln.split()[0]}" cannot be used inside a script. Nothing was run.')
            return [], False
    for n, ln in enumerate(lines, 1):
        print(f'{n:3}  {ln}')
    if not step and not confirm(f'Run all {len(lines)} lines? [y/N] ') == 'y':
        print('Nothing was run.')
        return [], False
    return lines, step


def confirm(prompt):
    """Ask a question; return the first letter of the answer ('q' on Ctrl-C/Ctrl-D)."""
    try:
        return input(prompt).strip().lower()[:1]
    except (EOFError, KeyboardInterrupt):
        print()
        return 'q'


def main():
    ip, port = get_target()
    signer = load_signer()
    try:
        d = connect(ip, port, signer)
    except Exception as e:
        print('Connection failed:', e)
        print('Is port 5555 open? Run "adb tcpip 5555" once from the PC.')
        return
    name = device_info(d)

    queue, step = [], False  # lines waiting from "run <file>"
    while True:
        if queue:
            line = queue.pop(0)
            if step:
                answer = confirm(f'\n{line}\nRun it? [y/N/q] ')
                if answer == 'q':
                    queue = []
                    print('Script stopped.')
                    continue
                if answer != 'y':
                    print('Skipped.')
                    continue
            else:
                print(f'\n{name}:{CWD}> {line}')
        else:
            try:
                line = input(f'{name}:{CWD}> ').strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
        if not line:
            continue
        if line in ('exit', 'quit'):
            break
        if line == 'help':
            print(__doc__)
            continue

        try:
            # Local a-Shell commands
            if line.startswith('!'):
                run_local(line[1:])
                continue
            if line == 'lcd' or line.startswith('lcd '):
                run_local('cd ' + line[3:].strip())
                continue

            parts = line.split()
            cmd = parts[0]

            if cmd == 'run':
                queue, step = load_script(line)
            elif cmd == 'reconnect':
                d.close()
                d = connect(ip, port, signer)
                name = device_info(d)
            elif cmd == 'cd':
                device_cd(d, line[2:])
            elif cmd == 'write':
                write_file(parts)
            elif cmd in ('push', 'pull', 'install', 'screenshot', 'shot', 'record'):
                try:
                    args = shlex.split(line)
                except ValueError as e:
                    print('Quote problem:', e)
                    continue
                for attempt in ((1,) if cmd == 'record' else (1, 2)):  # a recording is not repeated
                    try:
                        if not do_transfer(d, args) and queue:
                            queue = []
                            print('Script stopped: that line did not work.')
                        break
                    except Exception as e:
                        print(f'Transfer error ({type(e).__name__}): {e}')
                        if attempt == 2 or cmd == 'record':
                            print('Gave up. Send me the error line above.')
                            queue = []
                            break
                        print('Reconnecting and trying once more...')
                        try:
                            d.close()
                        except Exception:
                            pass
                        d = connect(ip, port, signer)
            else:
                if cmd == 'shell':
                    line = line[len('shell'):].strip()

                # Output redirection to a local file
                dev_cmd, mode, fname = split_redirect(line)
                if mode:
                    out = device_shell(d, dev_cmd)
                    with open(os.path.expanduser(fname), mode) as f:
                        f.write(out)
                    print(f'Saved to {fname}')
                    continue

                # Pipe device output into a local command
                dev_cmd, local_cmd = split_pipe(line)
                if local_cmd:
                    out = device_shell(d, dev_cmd)
                    with tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False) as tmp:
                        tmp.write(out)
                        tmp_path = tmp.name
                    try:
                        os.system(f'cat {shlex.quote(tmp_path)} | {local_cmd}')
                    finally:
                        os.remove(tmp_path)
                    continue

                if cmd == 'shell' and not dev_cmd:
                    continue
                out = device_shell(d, dev_cmd)
                print(out, end='' if out.endswith('\n') else '\n')
        except Exception as e:
            print('Error:', e)
            print('Type "reconnect" if the connection dropped.')
            if queue:
                queue = []
                print('Script stopped. The remaining lines were not run.')

    try:
        d.close()
    except Exception:
        pass


if __name__ == '__main__':
    main()
