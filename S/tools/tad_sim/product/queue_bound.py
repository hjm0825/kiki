"""Conservative queue evidence from a *closed* two-stream recording.

SQLite assigns the block id in the committing transaction. An SDK entry
continues to occupy capacity until both commit and any live publication
return. No duration here is a measurement of fsync or a score adjustment.
"""
from bisect import bisect_left


def _check(ok, message):
    if not ok:
        raise ValueError(message)


def reconstruct(db, writes, dispatch, sdk, diagnostics, waits):
    # The enclosing storage audit already checked deadlines, packets, indexed
    # events, ordering, step clocks, both content hashes and their run id.
    rows = db.execute(
        'SELECT b.id,b.stream,b.t,f.t,e.t FROM blocks b '
        'LEFT JOIN frames f ON b.id=f.block LEFT JOIN events e ON b.id=e.block ORDER BY b.id')
    return bounds(rows, writes, dispatch, sdk, diagnostics, waits)


def bounds(rows, writes, dispatch, sdk, diagnostics, waits):
    n = len(writes)
    _check(n == len(dispatch) == sdk['live_frames'] and n > 0, '归档计时长度不符')
    for receipt in (sdk,diagnostics):
        _check(all(type(receipt[k]) is int and receipt[k]>0 for k in
                   ('received','committed','peak_items','max_items','peak_bytes','max_bytes')) and
               receipt['received']==receipt['committed'] and
               receipt['peak_items']<=min(receipt['received'],receipt['max_items']) and
               receipt['peak_bytes']<=receipt['max_bytes'], '入队峰值或收尾与容量不符')
    after = [w['after_ns'] for w in writes]
    received = [d['received_ns'] for d in dispatch]
    for i, (w,d) in enumerate(zip(writes,dispatch)):
        _check(type(w['before_ns']) is type(after[i]) is type(received[i]) is int and
               type(w['sdk_ms']) is type(d['sdk_ms']) is int and w['sdk_ms']==d['sdk_ms']==i*50 and
               0<w['before_ns']<after[i]<received[i] and
               (not i or (after[i-1]<w['before_ns'] and received[i-1]<received[i])),
               '双流时钟不连续或倒序')
    frame_count = untimed = before = 0
    sdk_rows, frame_indexes, lower = [], [], []
    for block,stream,stamp,f,e in rows:
        _check(type(block) is int and type(stamp) in (int,float) and block==before+1, '全局提交序号或时刻不符')
        before = block
        if stream=='sdk':
            _check(frame_count<n and stamp==frame_count*50 and
                   ((type(f) in (int,float) and f==stamp and e is None) or
                    (type(e) in (int,float) and e==stamp and f is None)), 'SDK 事件与实录帧顺序不符')
            sdk_rows.append((block,int(stamp),len(lower),'frame' if f is not None else 'event'))
            if f is not None:
                frame_indexes.append(len(sdk_rows)-1)
                frame_count+=1
            continue
        _check(stream=='diagnostics' and f is None and e is None, '未知提交来源')
        if stamp==-1:
            untimed+=1
            continue
        i = len(lower)
        _check(i<n and stamp==i*50, '诊断原件顺序不符')
        # The diagnostic block cannot commit before receipt. A frame
        # appended before that instant but indexed later was still pending.
        ready = bisect_left(after,received[i])
        pending = max(0,ready-frame_count)
        _check(pending<=sdk['peak_items'], '帧积压下界超出原始峰值')
        lower.append(dict(ms=i*50,block=block,returned_frames=ready,indexed_before=frame_count,
                          pending_frames_min=pending))
    _check(frame_count==len(lower)==n and len(sdk_rows)==sdk['received']==sdk['committed'] and
           untimed>=1 and len(lower)+untimed==diagnostics['committed']+1, '索引提交量与双流回执不符')
    cap=sdk['max_items']
    # Each successfully queued entry, including the blocked one, was at
    # most peak_bytes. Only if their sum fits can byte pressure be excluded.
    count_only = 2*sdk['peak_bytes']<=sdk['max_bytes']
    # Even a short wait must have enough predecessors to make the
    # queue full. Events occupy the SDK sequence before their own frame.
    # The very first enqueue can never be blocked, even by byte pressure.
    required = cap if count_only else 1
    prior_index = -1
    prior_blocked = 0
    for idx, w in zip(frame_indexes, writes):
        event_count = idx - prior_index - 1
        frame_wait = w['blocked_after'] - w['blocked_before']
        event_waits = w['blocked_before'] - prior_blocked
        _check(frame_wait in (0, 1) and (not frame_wait or idx >= required) and
               0 <= event_waits <= min(event_count, max(0, idx - required)),
               '等待条数超过可阻塞的帧或事件数')
        prior_index, prior_blocked = idx, w['blocked_after']
    _check(prior_blocked == sdk['blocked'] and
           (not count_only or not prior_blocked or sdk['peak_items'] == cap),
           '累计等待或触顶时队列峰值不符')
    heads=[]
    crossings=waits['proven_crossings_ms']
    for k,ms in enumerate(crossings):
        _check(type(ms) is int and ms%50==0 and 0<=ms<n*50 and (not k or ms>crossings[k-1]) and
               writes[ms//50]['blocked_after']==writes[ms//50]['blocked_before']+1,
               '跨限时刻不属于该档或重复')
    if count_only:
        for ms in crossings:
            i=ms//50
            w=writes[i]
            j=frame_indexes[i]-cap
            _check(cap>=2 and j>=0 and sdk['peak_items']==cap,'跨限时刻与条数容量不符')
            block,old,_,kind=sdk_rows[j]
            second,_,known,_=sdk_rows[j+1]
            # The head may already have committed. Its successor cannot
            # commit until this head has left the single writer's queue.
            # The diagnostic receiver is serial; the latest received
            # packet may not have finished its own append yet.
            early=bisect_left(received,w['before_ns'])
            pending=max(0,early-1-known)
            age=max(0,w['before_ns']-after[old//50])
            _check(pending<=diagnostics['peak_items'],'诊断积压下界超出原始峰值')
            heads.append(dict(ms=ms,head_ms=old,kind=kind,block=block,successor_block=second,
                              sdk_ordinal=frame_indexes[i]+1,head_ordinal=j+1,
                              head_frame_after_ns=str(after[old//50]),append_before_ns=str(w['before_ns']),
                              elapsed_min_ns=age,received_before=early,indexed_before_successor=known,
                              diagnostics_pending_min=pending))
    peak=max(lower,key=lambda item:item['pending_frames_min'])
    selected=sorted({0,n-1,peak['ms']//50,*range(300,n,300)})
    return dict(version=1,scope='queue_lower_bounds',count_only=count_only,
                crossings=heads,checkpoints=[lower[i] for i in selected],peak=peak,
                sampled_diagnostics=n,untimed_blocks=untimed)
