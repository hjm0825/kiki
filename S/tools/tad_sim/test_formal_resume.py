"""4046 后仅在新副本更换监视值。合并 WAL 不跳过封存保护。"""
import json
from pathlib import Path
import sqlite3

import pytest

import formal_gate as gate
import formal_transition as transition
from formal import BATCH, digest
from formal_writer import FormalArchive, FormalDiagnostics
from test_formal_writer import fixture, spec


def test_three_admission_generations():
    prior = json.loads((Path(__file__).resolve().parents[3]/gate.DOCS/'formal/admission-4039.json').read_bytes())
    db = sqlite3.connect(':memory:')
    db.execute('CREATE TABLE formal_repairs(original,retry,review)')
    db.execute('INSERT INTO formal_repairs VALUES(4039,4046,?)',(json.dumps(dict(transition=prior)),))
    matches = transition.admission_matches
    current = transition.BOOT
    assert not matches(db,'later',current,current)
    db.execute('CREATE TABLE formal_mount(batch,receipt)')
    receipt = dict(previous=transition.NEW,current=current,previous_device=75,current_device=65,
                   entries=1849,links=160,targets=transition.LINKS,checkpoint=transition.CHECKPOINT)
    assert digest(receipt) == transition.MOUNT_PROOF
    db.execute('INSERT INTO formal_mount VALUES(?,?)',(BATCH,json.dumps(receipt)))
    for token in [*prior['tokens'],transition.LAST,'later']:
        expected = transition.OLD if token in prior['tokens'] else transition.NEW if token == transition.LAST else current
        for value in [transition.OLD,transition.NEW,current,'other']:
            assert matches(db,token,current,value) == (value == expected)
    db.execute('UPDATE formal_mount SET receipt=?',(json.dumps(dict(receipt,links=159)),))
    assert not matches(db,'later',current,current)


def test_monitor_checks_links_and_all_other_metadata(tmp_path,monkeypatch):
    # 复刻同种链接，不改动原件。用相同内容、不同文件名检验 readlink。
    a = tmp_path/'a'
    a.write_bytes(b'x')
    b = tmp_path/'b'
    b.write_bytes(b'x')
    stats = [(str(a),66309,20,1,2,3)]
    links = {}
    for i in range(160):
        name = str(i)+'.INFO'
        (tmp_path/name).symlink_to('a')
        links[name]='a'
        stats.append((str(tmp_path/name),65,i,1,1,1))
    prefix = [gate.ARCHIVE,gate.REVIEWS,gate.RULES,gate.PLAN,gate.CHECKS]
    old = [stats[0],*((s[0],75,*s[2:]) for s in stats[1:])]
    monkeypatch.setattr(transition,'LINKS',digest(links))
    monkeypatch.setattr(transition,'NEW',digest(prefix+[old]))
    monkeypatch.setattr(transition,'BOOT',digest(prefix+[stats]))
    monkeypatch.setattr(gate,'_inventory',lambda repo:stats)
    assert transition.mount_receipt(tmp_path)['links']==160
    for i,j in ((0,1),(0,2),(0,5),(1,1),(2,3)):
        original = stats[i]
        stats[i] = (*original[:j],original[j]+1,*original[j+1:])
        with pytest.raises(ValueError):
            transition.mount_receipt(tmp_path)
        stats[i] = original
    (tmp_path/'1.INFO').unlink()
    (tmp_path/'1.INFO').symlink_to('b')
    with pytest.raises(ValueError):
        transition.mount_receipt(tmp_path)


def test_final_writer_checkpoints_even_with_an_open_reader(tmp_path):
    run = tmp_path/'case'
    q = FormalArchive(tmp_path,spec(record=True),'case')
    d = FormalDiagnostics(run)
    reader = sqlite3.connect((run/'history.db').as_uri()+'?mode=ro',uri=True)
    try:
        reader.execute('SELECT count(*) FROM blocks').fetchone()
        q.append(fixture(0))
        d.append({'stepMessage':dict(timestamp=0,msgInfo=[])},0)
        q.finish({})
        assert (run/'history.db-wal').stat().st_size > 0
        d.close('')
        assert (run/'history.db-wal').stat().st_size == 0
        assert reader.execute('SELECT count(*) FROM blocks').fetchone() == (3,)
    finally:
        reader.close()
