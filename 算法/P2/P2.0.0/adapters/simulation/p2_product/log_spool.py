"""Stage only native coordinator/module logs on private tmpfs during acquisition."""
from contextlib import contextmanager, ExitStack
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import time


_RAM=Path('/dev/shm')
_RESERVE=64*1024*1024
_MODULES={'Ego_001-P2Product_Planning.log','Ego_001-C1Product_Control.log','Traffic.log','Enviroment.log'}
_ENGINE=re.compile(r'(txsim-local-service|txSimTraffic)\.[\w.-]+\.log\.(INFO|WARNING|ERROR|FATAL)\.(?:stlog)?\d{8}-\d{6}\.\d+')


def _require(ok, reason):
    if not ok:
        raise ValueError('原生日志 '+reason)


def _isolated():
    _require(os.getpid()==1 and socket.if_nameindex()==[(1,'lo')],'仅限隔离采集进程')
    mounts=Path('/proc/self/mountinfo').read_text().splitlines()
    _require(any(line.split()[4]==str(_RAM) and line.partition(' - ')[2].startswith('tmpfs ')
                 for line in mounts),'需要 /dev/shm tmpfs')


def _directory(stack,path,parent=None):
    fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW,dir_fd=parent)
    stack.callback(os.close,fd)
    return fd


def _space(fd,required):
    stats=os.fstatvfs(fd)
    _require(stats.f_bavail*stats.f_frsize>=required and stats.f_favail>=32,'空间或 inode 不足')


def _note(fd,event,**details):
    data=(json.dumps(dict(event=event,monotonic_ns=time.monotonic_ns(),**details),sort_keys=True)+'\n').encode()
    before=os.lseek(fd,0,os.SEEK_CUR)
    try:
        if os.write(fd,data)!=len(data):
            raise OSError('原生日志清单短写')
        os.fsync(fd)
    except OSError:
        os.ftruncate(fd,before)
        raise


def _identity(info):
    return (info.st_dev,info.st_ino,info.st_mode,info.st_nlink,info.st_size,info.st_mtime_ns,info.st_ctime_ns)


def _read_file(folder,name,identity,out=None):
    # Never follow a swapped link or wait on a substituted pipe.
    fd=os.open(name,os.O_RDONLY|os.O_NONBLOCK|os.O_NOFOLLOW,dir_fd=folder)
    try:
        _require(_identity(os.fstat(fd))==identity,'打开前文件变化 '+name)
        digest=hashlib.sha256()
        size=0
        while block:=os.read(fd,1024*1024):
            if out is not None and os.write(out,block)!=len(block):
                raise OSError('原生日志短写 '+name)
            digest.update(block)
            size+=len(block)
        info=os.fstat(fd)
        _require(_identity(info)==identity and size==info.st_size,'读取期间文件变化 '+name)
        if out is not None:
            os.fchmod(out,stat.S_IMODE(info.st_mode))
            os.utime(out,ns=(info.st_atime_ns,info.st_mtime_ns))
            os.fsync(out)
        return dict(bytes=size,sha256=digest.hexdigest())
    finally:
        os.close(fd)


def _inventory(folder):
    entries={}
    identities={}
    for name in sorted(os.listdir(folder)):
        info=os.stat(name,dir_fd=folder,follow_symlinks=False)
        _require(info.st_uid==os.geteuid() and info.st_nlink==1,'非本次独立文件 '+name)
        identities[name]=_identity(info)
        if stat.S_ISLNK(info.st_mode):
            target=os.readlink(name,dir_fd=folder)
            match=_ENGINE.fullmatch(target)
            _require(match and name==('UNKNOWN' if match[1]=='txSimTraffic' else match[1])+'.'+match[2],
                     '软链越界或名称不符 '+name)
            entries[name]=dict(target=target)
        else:
            _require(stat.S_ISREG(info.st_mode) and not info.st_mode&0o7111 and
                     (name in _MODULES or _ENGINE.fullmatch(name)),'混入非原生日志 '+name)
            entries[name]=_read_file(folder,name,identities[name])
    for name,item in entries.items():
        if 'target' in item:
            _require('sha256' in entries.get(item['target'],{}),'软链缺少同目录文件 '+name)
    return entries,identities


def _publish(src,dst,entries,identities):
    _require(not os.listdir(dst),'目标目录已混入文件')
    _space(dst,sum(item.get('bytes',0) for item in entries.values())+1024*1024)
    for name,item in entries.items():
        if 'target' in item:
            continue
        out=os.open(name,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600,dir_fd=dst)
        try:
            _require(_read_file(src,name,identities[name],out)==item,'复制期间源内容变化 '+name)
        finally:
            os.close(out)
    for name,item in entries.items():
        if 'target' in item:
            os.symlink(item['target'],name,dir_fd=dst)
    os.fsync(dst)
    _require(_inventory(dst)[0]==entries,'落盘清单或 SHA-256 不符')
    _require(_inventory(src)==(entries,identities),'封存期间源文件变化')


@contextmanager
def native_logs(state):
    """Enter after profile setup. Stop all native processes before leaving the scope."""
    _isolated()
    state=Path(state)
    with ExitStack() as stack:
        root=_directory(stack,state)
        profile=_directory(stack,'native-profile',root)
        try:
            os.mkdir('log',0o700,dir_fd=profile)
            os.fsync(profile)
        except FileExistsError:
            pass
        dst=_directory(stack,'log',profile)
        _require(not os.listdir(dst),'目标目录必须为空')
        ram=_directory(stack,_RAM)
        _space(ram,_RESERVE)
        _space(dst,_RESERVE)
        journal=os.open('native-logs.jsonl',os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,
                        0o600,dir_fd=root)
        stack.callback(os.close,journal)
        os.fsync(root)
        name='p2-native-'+secrets.token_hex(16)
        source=_RAM/name
        _note(journal,'planned',version=1,source=str(source),target='native-profile/log')
        phase='create'
        try:
            os.mkdir(name,0o700,dir_fd=ram)
            src=_directory(stack,name,ram)
            info=os.fstat(src)
            _require(info.st_uid==os.geteuid() and stat.S_IMODE(info.st_mode)==0o700 and not os.listdir(src),
                     'RAM 日志目录非私有或非空')
            _note(journal,'recording',device=info.st_dev,inode=info.st_ino)
            interrupted=True
            try:
                yield source
                interrupted=False
            finally:
                phase='inventory'
                entries,ids=_inventory(src)
                _note(journal,'inventory',interrupted=interrupted,entries=entries)
                phase='persist'
                _publish(src,dst,entries,ids)
                phase='verify'
                for path,fd in ((state,root),(state/'native-profile',profile),
                                (state/'native-profile/log',dst),(source,src)):
                    _require(os.path.samestat(path.lstat(),os.fstat(fd)),'目录身份变化 '+str(path))
                if not interrupted:
                    _require(_MODULES<=entries.keys(),'模块日志缺失')
                    main=entries.get('txsim-local-service.INFO',{}).get('target')
                    _require(all(entries.get(n,{}).get('bytes',0)>0 for n in (main,'Traffic.log','Enviroment.log')),
                             '协调器 INFO、Traffic 或 Enviroment 日志缺失或为空')
                    _space(src,1024*1024)
                    _note(journal,'verified',files=len(entries))
                    phase='cleanup'
                    for filename,identity in ids.items():
                        _require(_identity(os.stat(filename,dir_fd=src,follow_symlinks=False))==identity,
                                 '清理前源文件变化 '+filename)
                        os.unlink(filename,dir_fd=src)
                    _require(os.path.samestat(source.lstat(),info),'RAM 目录身份变化')
                    os.rmdir(name,dir_fd=ram)
                else:
                    _note(journal,'interrupted',files=len(entries),retained=True)
                    phase='dispatch'  # propagate the original body exception after archiving
        except BaseException as exc:
            _note(journal,'failed',phase=phase,error=type(exc).__name__,detail=str(exc)[:400])
            raise
