"""Build only immutable source copies. A dirty in-place build is never a measurement input."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[3]
PROJECT = Path(os.environ.get('P2_PROJECT',ROOT.parents[2]))
S = PROJECT/'S'


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def files(root):
    for path in sorted(root.rglob('*')):
        rel=path.relative_to(root)
        if (not path.is_file() or '__pycache__' in rel.parts or
            path.suffix not in ('.py','.sh','.cmd','.hpp','.cpp','.h','.msg','.srv','.txt','.xml','.in','.cmake')):
            continue
        yield rel


def resources(prefix):
    return {str(p.relative_to(prefix)):sha(p) for p in sorted(prefix.rglob('*'))
            if p.is_file() and '__pycache__' not in p.parts}


def check(build,program):
    release = json.loads((build/'candidate.json').read_bytes())
    if (release.get('status')!='development_candidate' or release.get('planning')!='P2.0.0' or
            release.get('control')!='C1.0.0' or release.get('log')!=sha(build/'build.log') or
            program.resolve()!=(build/'sdk/adapters/simulation/p2_sim').resolve()):
        raise ValueError('候选来源、测试记录或构建路径不符')
    if release['program']!=sha(program) or release['interfaces']!=resources(build/'control/install'):
        raise ValueError('规划程序或生成接口发生变化，请创建新构建')
    sources = {str(rel):sha(ROOT/rel) for rel in files(ROOT)}
    if sources!=release['sources'] or sources!={str(rel):sha(build/'source'/rel) for rel in files(build/'source')}:
        raise ValueError('P2 与隔离构建快照不一致，禁止混合版本')
    return release


def build_at(folder):
    if folder:
        build = folder.resolve()
        build.mkdir(mode=0o700)
    else:
        build = Path(tempfile.mkdtemp(prefix='p2-product-candidate-',dir=Path.home()))
    print('BUILD',build,flush=True)
    src=build/'source'
    for rel in files(ROOT):
        target=src/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes((ROOT/rel).read_bytes())
        if rel.suffix=='.sh':
            target.chmod(0o755)
    sources = {str(rel):sha(src/rel) for rel in files(src)}
    if sources!={str(rel):sha(ROOT/rel) for rel in files(ROOT)}:
        raise RuntimeError('创建快照期间输入改变')
    ctl=build/'control'
    for d in ('home','tmp','logs'):
        (ctl/d).mkdir(parents=True)
    env=dict(PATH='/usr/local/bin:/usr/bin:/bin',LANG='C.UTF-8',PYTHONDONTWRITEBYTECODE='1',
             OPENBLAS_NUM_THREADS='1',OMP_NUM_THREADS='1',HOME=str(ctl/'home'),TMPDIR=str(ctl/'tmp'),
             P2_PROJECT=str(PROJECT),ROS_LOG_DIR=str(ctl/'logs'),COLCON_HOME=str(ctl/'home/.colcon'),MAKEFLAGS='-j2')
    with (build/'build.log').open('xb') as f:
        def run(*argv,cwd=build):
            cmd=list(map(str,argv))
            f.write(('\n'+str(cmd)+'\n').encode())
            f.flush()
            proc=subprocess.run(cmd,env=env,cwd=cwd,stdout=f,stderr=subprocess.STDOUT)
            if proc.returncode:
                raise RuntimeError('构建或测试失败，详见 '+str(build/'build.log'))
        run('cmake','-S',src,'-B',build/'sdk','-DCMAKE_BUILD_TYPE=Release',
            '-DP2_BUILD_SIMULATION=ON','-DBUILD_TESTING=ON','-DCMAKE_EXPORT_COMPILE_COMMANDS=ON')
        run('cmake','--build',build/'sdk','-j4')
        run('ctest','--test-dir',build/'sdk','--output-on-failure','--repeat','until-fail:3')
        # Run the independent suite on the copied input, never on the working tree.
        paths=[src/'adapters/simulation',src/'tools',src,PROJECT,S/'maps',S,S/'tools/tad_sim',
               S/'vendor/tad-python-sdk-1.0.0']
        run('env','PYTHONPATH='+os.pathsep.join(map(str,paths)),S/'venv/bin/python',
            '-B','-m','unittest','discover','-v','-s',src/'adapters/simulation/p2_product',
            '-t',src/'adapters/simulation',cwd=src)
        run('bash','-ec','source /opt/ros/humble/setup.bash; exec colcon --log-base "$PWD/log" '
            'build --base-paths "$1" "$2" --merge-install --executor sequential --cmake-args '
            '-DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release','P2',src/'adapters/ros2',
            src/'adapters/perception_fuse_msgs',cwd=ctl)
        run('unshare','--user','--map-root-user','--net','--ipc','--pid','--fork','--kill-child',
            '--mount-proc','bash','-ec','ip link set lo up; source /opt/ros/humble/setup.bash; '
            'source "$1/install/local_setup.bash"; export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=155; '
            'exec "$2/venv/bin/python" -B -m unittest -v adapters.control.test_controller '
            'adapters.control.test_stopping adapters.control.test_vectors adapters.ros2.test_channel '
            'adapters.ros2.test_stop_channel tests.test_point_validation','P2',ctl,S,cwd=src)
        run('unshare','--user','--map-root-user','--net','--ipc','--pid','--fork','--kill-child',
            '--mount-proc','bash','-ec','ip link set lo up; source /opt/ros/humble/setup.bash; '
            'source "$1/install/local_setup.bash"; export ROS_LOCALHOST_ONLY=1 ROS_DOMAIN_ID=156; '
            'export P2_CONTROL_PREFIX="$1/install" P2_DDS_TEST=1 PYTHONPATH="$3:$PYTHONPATH"; '
            '"$2/venv/bin/python" -B -m unittest -v p2_product.cases.test_wall_prediction '
            'p2_product.cases.test_wall_dds; exit $?','P2',ctl,S,os.pathsep.join(map(str,paths)),cwd=src)
    program=build/'sdk/adapters/simulation/p2_sim'
    release=dict(program=sha(program),interfaces=resources(ctl/'install'),sources=sources,
                 compiler=subprocess.check_output(['c++','--version'],env=env,text=True).splitlines()[0],
                 cmake=subprocess.check_output(['cmake','--version'],env=env,text=True).splitlines()[0],
                 log=sha(build/'build.log'),status='development_candidate',planning='P2.0.0',control='C1.0.0')
    (build/'candidate.json').write_text(json.dumps(release,sort_keys=True,indent=2)+'\n')
    check(build,program)
    print('VERIFIED',release['program'],flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--output',type=Path,help='仅可指定新目录')
    build_at(parser.parse_args().output)
