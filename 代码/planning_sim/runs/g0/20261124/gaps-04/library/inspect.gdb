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
Probe('dji.cpp:339',[10],['u','num.dis','sptSet[u]'])
for n in [639,640]:Probe('dji.cpp:'+str(n),[20],['queued.cost'])
for n in [647,648,650]:Probe('dji.cpp:'+str(n),[20],['current_node','incoming_edge_index','target','queued.cost'])
for n in [695,696,697,698]:Probe('dji.cpp:'+str(n),[20],['current_node','outgoing_edge.v','edge_index','new_cost'])
Probe('tsp.cpp:21',[50])
for n in [57,60,63]:Probe('tsp.cpp:'+str(n),[55,60],['mode','type','djiplanner_.isinit_'])
Probe('tsp.cpp:89',[30],['i','j'])
Probe('tsp.cpp:166',[30],['T_','L_'])
for n in [172,187,189,224,225,226]:Probe('tsp.cpp:'+str(n),[30,40],(['i','T_','swap1','swap2'] if n==172 else ['i','T_','df','path_length_']))
end
run
