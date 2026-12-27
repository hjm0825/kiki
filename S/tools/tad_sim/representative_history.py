"""Q28-R1 派车前的只读旧档核验。在主进程汇总前必须退出所有读取进程。"""
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
import os
import threading

from formal import require


def _watch_parent():
    # 只存在于只读子进程。即使准入主进程在正常清池前意外退出，也不留下读档负载。
    parent=multiprocessing.parent_process()
    require(parent is not None and parent.pid==os.getppid() and parent.is_alive(),'旧档读取进程已失去父进程')
    def stop_on_exit():
        parent.join()
        os._exit(1)
    threading.Thread(target=stop_on_exit,daemon=True).start()


def checked_map(worker, jobs):
    """每项为 (运行号, 只读输入)，按原顺序返回。子进程不继承服务、数据库或派发锁。"""
    jobs=list(jobs)
    tokens=[token for token,_ in jobs]
    require(len(tokens)==len(set(tokens)),'重复旧档核验任务')
    if not jobs:
        return []
    limit=min(len(jobs),6,len(os.sched_getaffinity(0)))
    with ProcessPoolExecutor(max_workers=limit,mp_context=multiprocessing.get_context('spawn'),
                             initializer=_watch_parent) as pool:
        results=list(pool.map(worker,jobs))
    require([token for token,_ in results]==tokens,'旧档复验身份、数量或顺序变化')
    return results
