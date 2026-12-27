"""纯内存反例。无需 ROS、录制或数据库。"""
import base64
import math
from pathlib import Path
import struct
import unittest
from unittest.mock import patch
import zlib

from control_4259 import TASK,EPOCH,TOKEN,control,frozen,decode,body


def example():
    cmd=dict(ms=50,mono=800,seq=2,sequence=3,steer=0.,brake=1.,throttle=0.)
    age=dict(wall_ms=20.,sim_ms=0.,wall_only_expired=False,confirming_renewal=False)
    applied=dict(reason='accepted',accepted=True,source_ms=50,sdk_source_ms=50,brake=1.,steer=0.,
                 throttle=0.,sequence=3,frame=3)
    f=dict(sim_ms=100,monotonic_ns=1000,control=dict(applied,lease_age=age),
           navigation=dict(task=TASK,active=True),world=dict(token=TOKEN,epoch=EPOCH,ms=100),
           outputs=dict(applied_task=TASK,tracker=dict(task_id=TASK,scene_epoch=EPOCH,sequence=3),
                        stage_received=True))
    return f,dict(applied,ms=100,mono=900,seq=3),cmd


def grant(task=TASK,enabled=1):
    # Header(base_link) 含两个未定义对齐字节，随后是场景号、35 字节任务串、对齐和授权。
    b=bytes([0,1,0,0])+struct.pack('<iII10s2xQI35sxQBB',1,0,10,b'base_link',EPOCH,35,
                                      task.encode(),1,enabled,0)
    return dict(cdr_zlib=base64.b64encode(zlib.compress(b)).decode(),sdk_ms=0,ros_ns=10**9,
                monotonic_ns=5,sequence=15,type='carla_sim_msgs/msg/ControlLease',
                source='S.tx',clock_origin_ms=1000)


class Test(unittest.TestCase):
    def test_sidecars(self):
        # 使用本脚本路径作文件样本，模拟三种旁路文件存在
        for suffix in ('-journal','-wal','-shm'):
            with self.subTest(suffix=suffix),patch('os.path.lexists',lambda p:p.endswith(suffix)):
                self.assertRaises(ValueError,frozen,Path(__file__).absolute())

    def test_lease(self):
        topic='/sim/control_lease'
        self.assertTrue(decode(topic,grant())['enabled'])
        for record in (grant(TOKEN+'/2'),grant(enabled=2),dict(grant(),ros_ns=5)):
            self.assertRaises(ValueError,decode,topic,record)

    def test_physical_pose(self):
        g=dict(dimensions=dict(length=4,width=2),boundingBoxCenter=dict(x=.5,y=.25))
        self.assertEqual(body(189.,510.,0.,g)['front_to_fork_m'],.5)
        self.assertFalse(body(189.5,510.,0.,g)['within_entry'])
        self.assertAlmostEqual(body(189.,510.,math.pi/2,g)['front_to_fork_m'],2.25)
        self.assertRaises(ValueError,body,math.nan,0.,0.,g)

    def test_refuse_unconfirmed(self):
        control(*example())
        for field,value in [('wall_ms',501.),('sim_ms',501.),('wall_only_expired',1),('confirming_renewal',True)]:
            f,a,c=example()
            f['control']['lease_age'][field]=value
            self.assertRaises(ValueError,control,f,a,c)

    def test_wrong_command_or_task(self):
        for target,key,v in [('navigation','task',TOKEN+'/2'),('tracker','scene_epoch',EPOCH+1),
                             ('command','ms',0),('command','seq',4),('command','mono',999),
                             ('applied','frame',4),('command','brake',0.),('applied','accepted',False)]:
            f,a,c=example()
            record=dict(navigation=f['navigation'],tracker=f['outputs']['tracker'],command=c,applied=a)
            record[target][key]=v
            self.assertRaises(ValueError,control,f,a,c)

    def test_denied_brakes(self):
        f,a,_=example()
        for r in (f['control'],a):
            r.update(sequence=0,source_ms=None,accepted=False,reason='control_not_allowed')
        f['control']['lease_age'].update(wall_ms=2100,wall_only_expired=True)
        control(f,a,None)
        for key,value in [('brake',.9),('throttle',.05),('steer',.1),('source_ms',50)]:
            f,a,_=example()
            for r in (f['control'],a):
                r.update(sequence=0,source_ms=None,accepted=False,reason='control_not_allowed')
                r[key]=value
            self.assertRaises(ValueError,control,f,a,None)


if __name__=='__main__':
    unittest.main()
