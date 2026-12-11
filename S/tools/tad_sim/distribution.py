"""Check and obtain the files of a TAD SIM desktop release."""
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[2]


def digest(path):
    value = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            value.update(chunk)
    return value.hexdigest()


def matches(path, artifact):
    return (path.is_file() and path.stat().st_size == artifact['bytes']
            and digest(path) == artifact['sha256'])


def obtain(root, artifact):
    target = root / artifact['path']
    if matches(target, artifact):
        return target
    if not artifact.get('urls'):
        raise ValueError(f'发行文件缺失或校验错误，请重新取得此发行版本：{target}')
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(target.suffix + '.part')
    errors = []
    for url in artifact['urls']:
        if part.exists() and part.stat().st_size >= artifact['bytes']:
            if matches(part, artifact):
                part.replace(target)
                return target
            part.unlink()
        flags = ['curl', '--fail', '--location', '--retry', '2', '--connect-timeout', '20',
                 '--speed-limit', '1', '--speed-time', '60']
        result = subprocess.run([*flags, '--continue-at', '-', '-o', str(part), url])
        if result.returncode == 33:
            result = subprocess.run([*flags, '-o', str(part), url])
        if result.returncode:
            errors.append(f'{url} (curl {result.returncode})')
            continue
        if matches(part, artifact):
            part.replace(target)
            return target
        errors.append(f'{url} (SHA-256 或文件大小不符)')
        part.unlink(missing_ok=True)
    raise ValueError('取得发行文件失败，重新运行安装脚本可重试：' + ', '.join(errors))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    manifest = json.loads((ROOT / 'distribution.json').read_text())
    cache = ROOT / 'packages'
    cache.mkdir(exist_ok=True)
    with (cache / '.downloads.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        for artifact in manifest['files']:
            if args.check:
                if not matches(ROOT / artifact['path'], artifact):
                    raise ValueError('校验失败：' + artifact['path'])
            else:
                obtain(ROOT, artifact)
    print(f"{manifest['tag']}：{len(manifest['files'])} 项发行文件 SHA-256 校验通过")


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc))
