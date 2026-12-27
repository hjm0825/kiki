"""纯内存反例。只提取现有 align，不加载 ROS、不读实录、不启动服务。"""
import ast
from pathlib import Path
import unittest


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def current_align():
    root=next(p for p in Path(__file__).resolve().parents if (p/'S/tools/tad_sim').is_dir())
    source=root/'S/tools/tad_sim/representative_wait_window.py'
    defs=[r for r in ast.parse(source.read_text()).body if isinstance(r,ast.FunctionDef) and r.name=='align']
    f,=defs
    scope=dict(require=require)
    exec(compile(ast.Module(body=[f],type_ignores=[]),str(source),'exec'),scope)
    return scope['align']


align=current_align()


class Ready:
    """仅模拟真实执行器的两个属性。等待参数变化时重取快照，每个就绪订阅每轮取一条。"""
    def __init__(self,queues):
        self.queues={k:list(v) for k,v in queues.items()}
        self.timeout=None
        self.ready=None
        self.trace=[]
        self.tick=0
        self.sleeps=[]

    def take(self,timeout):
        if self.ready is None or timeout!=self.timeout:
            self.timeout=timeout
            self.ready=iter(k for k in [n for n,q in self.queues.items() if q])
        key=next(self.ready,None)
        if key is None:
            self.ready=None
            # 模型没有未来到达。正等待只在就绪集合为空时发生。
            if timeout:
                self.sleeps.append((self.tick,timeout))
                self.tick+=timeout
            return False
        self.trace.append(self.queues[key].pop(0))
        self.tick+=1
        return True

    def drain(self):
        while self.take(0):
            pass

    def original(self,span):
        end=self.tick+span
        while self.tick<end:
            self.take(end-self.tick)
        self.drain()

    def snapshot(self,timeout):
        """模拟一次独立就绪轮。先取完整的本轮，处理期间不改变参数或丢弃余项。"""
        self.ready=None
        available=[k for k in self.queues if self.queues[k]]
        if not available and timeout:
            self.sleeps.append((self.tick,timeout))
            self.tick+=timeout
        for key in available:
            self.trace.append(self.queues[key].pop(0))
            self.tick+=1

    def blocking_fallback(self,span):
        """反例只模拟空快照后单次阻塞、再改零等待的做法。"""
        end=self.tick+span
        worked=False
        while self.tick<end:
            if self.take(0):
                worked=True
            elif worked:
                worked=False
            else:
                # 此时刚取得一个空快照。保留原等待上界。
                self.take(end-self.tick)
        self.drain()


def samples(tokens):
    codes=[(4,i,100*i) for i,s in enumerate(tokens,1) if s[0]=='E']
    waits=[dict(sequence=i,monotonic_ns=100*i) for i,s in enumerate(tokens,1) if s[0]=='W']
    return codes,waits


CYCLES=[dict(code=4,wait=k) for k in (10,20,30)]
PAIRS=dict(e=['E1','E2','E3'],w=['W1','W2','W3'])


class TestWindows(unittest.TestCase):
    def test_same_counts_interleaving(self):
        model=Ready(PAIRS)
        model.original(2)
        model.original(2)
        self.assertEqual(model.trace,['E1','E2','E3','W1','W2','W3'])
        with self.assertRaisesRegex(ValueError,'导航错误码或等待到达顺序不符'):
            align(CYCLES,*samples(model.trace))

    def test_equal_time_slots_retain_snapshot(self):
        model=Ready(PAIRS)
        for span in (1,1,1):
            model.snapshot(span)
        self.assertEqual(model.trace,['E1','W1','E2','W2','E3','W3'])
        align(CYCLES,*samples(model.trace))

    def test_twenty_two_already_ready_pairs(self):
        # 与 monitor_probe 的合成点数对照。这里没有真实 DDS 或墙钟时延。
        model=Ready(dict(e=['E']*22,w=['W']*22))
        for timeout in [1]+[0]*23:
            model.snapshot(timeout)
        self.assertEqual(''.join(model.trace),'EW'*22)
        align([dict(code=4,wait=True)]*22,*samples(model.trace))

    def test_reverse_is_separate(self):
        model=Ready(dict(reversed(PAIRS.items())))
        for timeout in (1,0,0):
            model.snapshot(timeout)
        with self.assertRaisesRegex(ValueError,'等待回调早于错误码'):
            align(CYCLES,*samples(model.trace))

    def test_empty_wait_bounded(self):
        model=Ready(dict(e=[],w=[]))
        model.snapshot(3)
        self.assertEqual((model.sleeps,model.trace),([(0,3)],[]))

    def test_unrelated_topics_visited(self):
        model=Ready(dict(other=['x','y','z'],**PAIRS))
        for timeout in (1,0,0):
            model.snapshot(timeout)
        self.assertEqual(model.trace,['x','E1','W1','y','E2','W2','z','E3','W3'])
        align(CYCLES,*samples(model.trace))

    def test_blocking_wakeup_then_reset_also_crosses(self):
        model=Ready(dict(e=[],w=[]))
        self.assertFalse(model.take(0))
        # 空快照之后进入阻塞。设本次醒来时两个订阅都已就绪。
        for key,values in PAIRS.items():
            model.queues[key].extend(values)
        self.assertTrue(model.take(1))
        # 从正等待切到零等待，待处理的 W1 失去本轮机会。
        model.blocking_fallback(6)
        self.assertEqual(model.trace,['E1','E2','W1','E3','W2','W3'])
        with self.assertRaisesRegex(ValueError,'导航错误码或等待到达顺序不符'):
            align(CYCLES,*samples(model.trace))

    def test_deadline_preserves_partial_zero_snapshot(self):
        model=Ready(PAIRS)
        self.assertTrue(model.take(0))
        model.drain()
        self.assertEqual(model.trace,['E1','W1'])
        self.assertEqual(model.queues,dict(e=['E2','E3'],w=['W2','W3']))

    def test_late_wait_still_rejected(self):
        model=Ready(dict(e=PAIRS['e'],w=[]))
        model.snapshot(1)
        model.snapshot(1)
        model.queues['w'].extend(PAIRS['w'])
        for timeout in (1,0,0):
            model.snapshot(timeout)
        with self.assertRaisesRegex(ValueError,'导航错误码或等待到达顺序不符'):
            align(CYCLES,*samples(model.trace))

    def test_missing_and_tied_times(self):
        errors,items=samples(['E1','W1','E2','W2','E3','W3'])
        with self.assertRaises(ValueError):
            align(CYCLES,errors,items[:-1])
        with self.assertRaises(ValueError):
            align(CYCLES,errors[:-1],items)
        errors[1]=(4,3,items[0]['monotonic_ns'])
        with self.assertRaisesRegex(ValueError,'导航错误码或等待到达顺序不符'):
            align(CYCLES,errors,items)


if __name__=='__main__':
    unittest.main()
