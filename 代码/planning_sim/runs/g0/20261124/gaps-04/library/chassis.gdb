set pagination off
set confirm off
set debuginfod enabled off
set disable-randomization off
set print thread-events off
set print elements 8
python
import gdb
stage=-1
all_probes=[]
def val(expr):
    try: return str(gdb.parse_and_eval(expr))
    except gdb.error as e: return 'unavailable'
class Probe(gdb.Breakpoint):
    def __init__(self,where,allowed,fields=()):
        super().__init__(where,internal=True)
        self.where=where
        self.allowed=allowed
        self.fields=fields
        self.enabled=False
        all_probes.append(self)
    def stop(self):
        print('GAPOBS',stage,self.where,'thread',gdb.selected_thread().num,' '.join('%s=%s'%(k,val(k)) for k in self.fields))
        return False
class Stage(gdb.Breakpoint):
    def stop(self):
        global stage
        stage=int(gdb.parse_and_eval('tag'))
        for p in all_probes:p.enabled=stage in p.allowed
        print('GAPSTAGE',stage)
        return False
Stage('marker(int)',internal=True)
Probe('tsp.cpp:19',[50],['djiplanner_.chassistype_'])
Probe('tsp.cpp:57',[55,60],['mode','type','djiplanner_.isinit_','djiplanner_.chassistype_'])
end
run
