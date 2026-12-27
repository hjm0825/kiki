"""从已关闭台账检查锁定录制、原生场景及双流凭证。只允许已逐份列名的早期记录。"""
from collections import Counter
import json
from pathlib import Path
import sys

from formal import PLAN,approved,digest,require
from formal_archive import Catalog
from formal_archive_inputs import restore
from formal_gate import DOCS
from formal_writer import completion
from probes.isolated import ROOT
from release_store import digest_file


def legacy_record(m,entry):
    snap = dict(m['snapshot'])
    snap['scene_digest'] = snap.pop('native_scene_digest')
    return dict(token=m['run_id'],slot=m['campaign']['slot'],original_seal=m['formal']['scene_binding'],
                old_checked=digest([m['binding'],snap]),manifest_sha256=entry['manifest'],source=entry['origin'])


def receipt(run,result,entry,history):
    m = run.manifest
    key = run.run_id
    fields = ('write_queue' in m,'completion' in result,(run.path/'formal-finished.json').is_file())
    if key in history:
        require(not any(fields) and history[key]==legacy_record(m,entry)
                and m['formal']['roads']==['static'],'早期快照错配或混有新凭证')
        return '早期锁定'
    require(all(fields) and completion(run)==result['completion'],'双流收尾结果不符')
    return '双流'


def check(closed):
    require(closed.parent==ROOT/'runs' and (closed/'before.json').read_bytes()==(closed/'after.json').read_bytes(),
            '关闭来源')
    state = closed/'S/runs/tad-sim'
    db = state/'batches.sqlite'
    stamp = digest_file(db)
    migration = json.loads((ROOT.parent/DOCS/'formal/async-migration.json').read_bytes())
    require(digest(migration)=='e188119a3ec87495a067dd3638bc1af050403d374747df927bde3a5ecd8d31ff','历史记录')
    history = {x['token']:x for x in migration['records']}
    cat = Catalog(state,ROOT)
    require(len(history)==15 and history.keys()<=cat.entries.keys(),'缺失早期记录')
    rows = {digest(r):r for r in approved(state)[0]}
    records = []
    for token,entry in cat.entries.items():
        run = cat.recorded_run(token)
        m = run.manifest
        ref = m['campaign']
        row = rows[ref['cid']]
        require(m['formal']['condition_id']==row['id'] and m['binding']['revision']==ref['revision']
                and m['events_complete'] and m['record'] is True and not m.get('baseline_id')
                and not {'pilot','q18'} & m.keys(),'录制状态或绑定修订')
        site,scene = restore(run.path.parent.parent,m['snapshot'],m['binding'])
        kind = receipt(run,cat.results[token],entry,history)
        records.append(dict(token=token,slot=entry['slot'],source=entry['origin'],manifest=entry['manifest'],
                            sealed=scene.digest,bundle=site.bundle.identity,receipt=kind,
                            completion=digest(cat.results[token]['completion']) if token not in history else None))
    require(stamp==digest_file(db),'核查期间来源变化')
    return dict(plan=PLAN,source=closed.name,ledger=stamp,records=records,formal_executed=0,
                counts=Counter(r['receipt'] for r in records))


if __name__=='__main__':
    print(json.dumps(check(Path(sys.argv[1]).resolve()),ensure_ascii=False,indent=2))
