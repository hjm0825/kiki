"""追加日志的常规读取及正式读取必须返回同样的行与偏移。"""
import errno
import os

import pytest

from adapter import log_tail as logs


def pull(stream):
    found=[]
    while True:
        start=stream.tell()
        data=stream.readline()
        if not data.endswith(b'\n'):
            stream.seek(start)
            return found
        found.append((start,data))


def feeds():
    yield b''
    yield b'event0\nnext'
    yield b'\n\n\xff\xfe\r\n'
    yield b'a'*19005
    yield b'c'*201+bytes([10])
    yield b'\x00'+b'b\n'*11000+b'no-tail'
    yield b''
    yield b'\n'


def test_append_with_partial_records_empty_reads_and_page_boundaries(tmp_path):
    p=tmp_path/'log'
    with p.open('ab',buffering=0) as writer, logs.open_log(p,True) as new, logs.open_log(p,False) as old:
        append=b''
        got=[]
        for chunk in feeds():
            writer.write(chunk)
            append+=chunk
            expected=pull(old)
            seen=pull(new)
            got.extend(d for off,d in seen)
            assert expected==seen and old.tell()==new.tell()
            assert pull(new)==[]
        assert b''.join(got)==append
        assert logs.receipt(new)['offset']==len(append)
        assert logs.receipt(new)['method']=='sendfile'
        assert not isinstance(old.raw,logs._LogInput)
        assert logs.receipt(None) is None
        new.seek(3)
        assert new.read(43)==append[3:46]
        new.seek(-3,2)
        assert new.readline()==append[-3:]


def test_eof_stays_at_offset_and_sees_append(tmp_path):
    p=tmp_path/'log'
    p.touch()
    with logs.open_log(p,True) as stream:
        assert not stream.readline() and stream.tell()==0
        p.write_bytes(b'early')
        assert not pull(stream)
        assert stream.tell()==0
        with p.open('ab') as writer:
            writer.write(b'-late\nz\n')
        assert pull(stream)==[(0,b'early-late\n'),(11,b'z\n')]


def test_short_sendfile_and_file_position(tmp_path,monkeypatch):
    p=tmp_path/'log'
    p.write_bytes(b'one\ntwo\nthree\n')
    send=os.sendfile
    monkeypatch.setattr(os,'sendfile',lambda w,r,offset,n:send(w,r,offset,min(n,2)))
    with logs.open_log(p,True) as stream:
        assert pull(stream)==[(0,b'one\n'),(4,b'two\n'),(8,b'three\n')]
        assert stream.tell()==14 and stream.raw.transferred==14 and stream.raw.requests>=8


@pytest.mark.parametrize('code',[errno.EINVAL,errno.EOPNOTSUPP,errno.ENOSYS,errno.EXDEV])
def test_unsupported_operation_reads_from_correct_offset(tmp_path,monkeypatch,code):
    p=tmp_path/'log'
    p.write_bytes(b'one\n')
    def unsupported(*_):
        raise OSError(code,'test')
    with logs.open_log(p,True) as stream:
        assert pull(stream)==[(0,b'one\n')]
        monkeypatch.setattr(os,'sendfile',unsupported)
        with p.open('ab') as writer:
            writer.write(b'two\n')
        assert pull(stream)==[(4,b'two\n')]
        report=logs.receipt(stream)
        assert report['method']=='read' and report['fallback_errno']==code
        assert report['read_requests']>=2 and report['pipe_requests']>=2
        assert report['requests']==report['read_requests']+report['pipe_requests']
        assert report['offset']==report['transferred']==8
        with p.open('ab') as writer:
            writer.write(b'three\n')
        assert pull(stream)==[(8,b'three\n')]
        assert logs.receipt(stream)['transferred']==14


@pytest.mark.parametrize('kind',['error','short'])
def test_failure_propagates_without_leaking_descriptors(tmp_path,monkeypatch,kind):
    p=tmp_path/'log'
    p.write_bytes(b'line\n')
    def fault(*_):
        raise OSError(errno.EIO,'read failed')
    ends=[]
    pipe=os.pipe2
    def remember(flags):
        ends.extend(pipe(flags))
        return ends
    monkeypatch.setattr(os,'pipe2',remember)
    if kind=='error':
        monkeypatch.setattr(os,'sendfile',fault)
    else:
        monkeypatch.setattr(os,'readv',lambda *_:1)
    with logs.open_log(p,True) as stream:
        with pytest.raises(OSError):
            stream.readline()
        assert len(ends)==2
        for fd in ends:
            with pytest.raises(OSError):
                os.fstat(fd)


def test_raw_handles_empty_and_rejects_readonly_destination(tmp_path):
    p=tmp_path/'log'
    p.write_bytes(b'a')
    with logs._LogInput(p) as raw:
        assert raw.readinto(bytearray(0))==0
        with pytest.raises(TypeError):
            raw.readinto(b'hi')
        assert raw.tell()==0
