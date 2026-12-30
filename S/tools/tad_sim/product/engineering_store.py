"""Explicit P2 engineering imports, separate from the legacy ROS module registry."""
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

from ego_config import EgoConfig, encode
from module_parameters import Parameters
from release_store import FROZEN, digest_file, identity, registered

from .contract import ensure
from .engineering_release import (
    CAPPED, DEFAULT, NAME, PACKAGE, PROGRAM, RECORD, SPEED, VERSION, plain, verify,
)


CONTROL = identity(FROZEN['C1_Control']['registration'])
NOTE = ('本机 P2.0.0 工程构建，未发布。仅经独立 T100 仿真适配器连接 C1.0.0。'
        '切换速度插件不会改变完整版本。限速插件只适用于另行登记的无障碍直道。')


class EngineeringParameters(Parameters):
    def __init__(self, metadata):
        super().__init__(metadata['identity'])
        plugins = metadata['plugins']
        self.plugins = plugins
        for role in ('behavior', 'path', 'speed'):
            self.load('p2_product', {role:plugins[role]['id']}, 'p2_product.deployment.PLUGINS')
        self.load('p2_product', dict(step_ms=metadata['step_ms']), 'p2_product.scenarios.STEP')
        self.load('p2_product', dict(vehicle=metadata['vehicle']), 'p2_product.scenarios.vehicle')
        self.rules[SPEED] = dict(label='速度插件', unit='ID', limits={},
            meaning='默认按速度包络规划。限速插件仅支持已登记的无障碍直道工况',
            choices=[DEFAULT, CAPPED], effect='next_start')
        self.validate(self.values)

    def validate(self, values):
        result = super().validate(values)
        ensure(result[SPEED] in (DEFAULT, CAPPED), '工程版未登记此速度插件')
        return result


class EngineeringEgos(EgoConfig):
    def blockers(self, config):
        # P2 and C1 deliberately keep different public protocols. Only the
        # installed P2Product adapter is allowed to bridge this exact pair.
        if config.get('selected') != dict(planning=VERSION,control='C1.0.0'):
            return super().blockers(config)
        failures = {}
        for role,version in config['selected'].items():
            try:
                saved = config['versions'][version]
                entry = self.catalog(version)
                ensure(saved['identity'] == entry.identity and entry.identity['role'] == role,
                       '模块身份不一致')
                if role == 'planning':
                    ensure(type(entry) is EngineeringParameters and entry.identity['registration'] == NAME
                           and entry.identity['interface'] == 'p2-simulation-v3', '缺少专用规划适配器')
                else:
                    ensure(entry.identity == CONTROL, '需要与原交付物一致的 C1.0.0')
                entry.validate(saved['values'])
            except (ValueError, KeyError, TypeError, OSError) as exc:
                failures[role] = version+' · '+str(exc)
        return failures


def conflict(registry):
    ensure(not any(identity(r).get('version') == VERSION for r in registered(registry.store)),
           '已有其他注册名声称是 P2.0.0，拒绝混合不同构建')


class EngineeringStore:
    """A session can inspect only the exact package paired with its local build."""
    def __init__(self, registry, build):
        self.registry, self.build = registry, build
        self.root = registry.store/NAME
        self.bound = digest_file(plain(build.folder/RECORD))
        self.offer = None

    def read(self, installed=False):
        conflict(self.registry)
        marker = plain(self.build.folder/RECORD)
        ensure(digest_file(marker) == self.bound, '本次工作台的工程构建登记已改变')
        try:
            archive = self.root/PACKAGE if installed else None
            row = verify(self.build, archive)
        except (BadZipFile, RuntimeError, EOFError, NotImplementedError) as exc:
            raise ValueError('无法校验工程模块包') from exc
        ensure(digest_file(marker) == self.bound and row['metadata']['control'] == CONTROL,
               '工程构建登记或指定 C1 构建已改变')
        if installed:
            ensure(digest_file(plain(self.root/'p2_sim')) == row['metadata']['identity']['build_sha256']
                   and (self.root/'p2_sim').stat().st_mode & 0o7777 == 0o500
                   and plain(self.root/'origin.json').read_bytes() == encode(row).encode()
                   and {p.name for p in self.root.iterdir()} == {'p2_sim',PACKAGE,'origin.json'},
                   '私有库安装内容与原工程包不一致')
        return row

    def parameters(self):
        ensure(self.root.is_dir(), '尚未导入 P2.0.0 工程包')
        return EngineeringParameters(self.read(installed=True)['metadata'])

    def scan(self):
        self.offer = None
        record = self.read()
        key = secrets.token_hex(16)
        self.offer = key,record['package_sha256']
        return dict(directory='工作台指定的工程构建', packages=[
            dict(token=key,file=PACKAGE,name=NAME,kind='planning')])

    def selected(self, key):
        ensure(self.offer and self.offer[0] == key, '工程候选已失效，请重新核对')
        record = self.read()
        ensure(record['package_sha256'] == self.offer[1], '扫描后工程包已改变')
        return dict(identity=record['metadata']['identity'], sha256=self.offer[1])

    def install(self, key):
        selected = self.selected(key)
        record = self.read()
        ensure(record['package_sha256'] == selected['sha256'], '导入候选已变化')
        self.registry.store.mkdir(mode=0o700, parents=True, exist_ok=True)
        ensure(self.registry.store.resolve(strict=True) == self.registry.store and
               not self.root.is_symlink(), '私有算法库路径有误')
        if not self.root.exists():
            with TemporaryDirectory(dir=self.registry.store, prefix='.engineering-') as temp:
                base = Path(temp)/NAME
                base.mkdir(mode=0o700)
                package = base/PACKAGE
                package.write_bytes(plain(self.build.folder/PACKAGE).read_bytes())
                ensure(digest_file(package) == selected['sha256'], '复制期间工程包已改变')
                with ZipFile(package) as archive:
                    (base/'p2_sim').write_bytes(archive.read(PROGRAM))
                (base/'p2_sim').chmod(0o500)
                ensure(digest_file(base/'p2_sim') == selected['identity']['build_sha256'],
                       '安装程序与本次规划构建不一致')
                (base/'origin.json').write_bytes(encode(record).encode())
                conflict(self.registry)
                ensure(not self.root.exists() and not self.root.is_symlink(), '已有同名工程安装')
                base.rename(self.root)
        ensure(self.read(installed=True) == record, '禁止覆盖已有工程模块')
        self.offer = None
        return dict(module=selected['identity'], package_sha256=selected['sha256'])


def package_identity(config):
    """Serialize only the engineering module selection, never execute a package in the editor."""
    plan = config['versions'][VERSION]
    control = config['versions']['C1.0.0']
    identity = plan['identity']
    return dict(planner_sha256=identity['build_sha256'], sources_sha256=identity['source_sha256'],
                interfaces_sha256=identity['protocol_sha256'],
                control_sha256=control['identity']['build_sha256'],
                parameter_sha256=control['identity']['parameter_sha256'],
                speed=plan['values'][SPEED])
