"""只读对照五次同组实录中的原生日志，区分文件顺序和因果关系。"""
import hashlib
import json
from recording_storage import open_binary
from audit_incident import CHECKPOINT, EVIDENCE, P, ROOT, SOURCE, TOKEN, read, require

HASHES = {
    3943: '11fb90e1224341bfa395031fc51d8da0458701df4cd1aa84c98c08b4260f061c',
    4268: 'c9f5d433892d6ef597106083d79e23a1781e89abdc83de9dfb0c271cd26fd120',
    3944: '7eca4038b6db1468b8c9708d90c8067738b8bb2f21dc7d65cce8ce28573026f2',
    3945: '3b5b134506877e9e8cec75191ae623d63a6c0e8b8e2b49afa76058f68aa8b025',
    4276: '5df048763fbe63319500b828cc88bb1ef6c5dd8d0521fb59681021f6994e2e10',
}


def inspect():
    ck = read(CHECKPOINT)
    bindings = {r['slot']:(r['source'],r['token']) for r in ck['records'] if r['slot'] in (4268,3944)}
    for n in (3943,3945):
        doc = read(EVIDENCE/f'interruption-{n}.json')
        bindings[n] = doc['source'],doc['original']
    bindings[4276] = SOURCE.name,TOKEN
    require(set(bindings)==set(HASHES) and len(set(bindings.values()))==5, '原件绑定不全')
    result = []
    for n,sha in HASHES.items():
        source,token = bindings[n]
        run = ROOT/'S/runs'/source/'S/runs/tad-sim/runs'/token
        require(run.resolve(strict=True)==run and (n!=4276 or run==P),'实录来源改变')
        with open_binary(run,'native-planning.log') as fp:
            data = fp.read()
        require(hashlib.sha256(data).hexdigest()==sha,'规划日志原文变化')
        rows = data.decode('utf-8',errors='replace').splitlines()
        hits = [(i,line) for i,line in enumerate(rows,1) if '*** SIGABRT' in line or 'what():' in line]
        signals = [(i,line) for i,line in enumerate(rows,1) if 'signal_handler(SIGINT/SIGTERM)' in line]
        expected = {3943:[10771,10774],4276:[10847,10850,10910,10913]}.get(n,[])
        require([i for i,_ in hits]==expected and signals,'原生日志异常或退出信号位置不同')
        if hits:
            require(any('[move_base-' in line and i<hits[-2][0] for i,line in signals)
                    and 'Asked to publish result for goal that does not exist' in hits[-2][1]
                    and '[move_base-' in hits[-1][1], 'move_base 日志次序变化')
        if n==4276:
            require(10845 in [i for i,_ in signals] and "node's context is invalid" in hits[0][1]
                    and 'PID '+str(read(P/'lp-rejection.json')['observations']['new_pid'])+' ' in hits[1][1],
                    '新 LP 异常与现场进程不一致')
        result.append(dict(source=source, token=token, slot=n, raw_sha256=sha, lines=len(rows),
                           signals=signals, exception_or_abort=hits))
    return dict(diagnostic_only=True, allow_continue=False, signed_off=False, file_order_only=True,
                causal_inference=False, runs=result)


if __name__=='__main__':
    print(json.dumps(inspect(),ensure_ascii=False,sort_keys=True,allow_nan=False,indent=2))
