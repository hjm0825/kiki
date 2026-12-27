"""正式 SDK 的本地追加日志读取。沿用 BufferedReader 的整行、偏移及半行重读语义。"""
import errno
import io
import os
import sys
import time


class _LogInput(io.FileIO):
    """管道只在一次 readinto 内存在，无后台采样、额外队列或跨帧预读。"""
    def __init__(self,path):
        super().__init__(path,'rb')
        self.pipe=sys.platform.startswith('linux') and hasattr(os,'pipe2') and hasattr(os,'sendfile')
        self.requests=self.pipe_reads=self.transferred=self.max_us=0
        self.fallback_errno=None

    def readinto(self,buffer):
        start=time.monotonic_ns()
        n=self._receive(buffer) if self.pipe else super().readinto(buffer)
        # 两种路径均计入成功的底层请求，含 EOF 和半行重读。逐行消费量另见 offset。
        if n is not None:
            self.requests+=1
            self.pipe_reads+=int(self.pipe)
            self.transferred+=n
            self.max_us=max(self.max_us,(time.monotonic_ns()-start)//1000)
        return n

    def _receive(self,buffer):
        with memoryview(buffer).cast('B') as view:
            if view.readonly:
                raise TypeError('需可写的读取缓冲区')
            if not view:
                return 0
            # 读写两端均不等待对方。内核可在页边界短读，由 BufferedReader 继续。
            r,w=os.pipe2(os.O_CLOEXEC|os.O_NONBLOCK)
            try:
                try:
                    n=os.sendfile(w,self.fileno(),None,min(len(view),io.DEFAULT_BUFFER_SIZE))
                except OSError as exc:
                    if exc.errno not in (errno.EINVAL,errno.ENOSYS,errno.EOPNOTSUPP,errno.EXDEV):
                        raise
                    self.pipe=False
                    self.fallback_errno=exc.errno
                    return super().readinto(view)
                if n and os.readv(r,[view[:n]])!=n:
                    raise OSError('本地日志转读不完整')
                return n
            finally:
                os.close(r)
                os.close(w)


def open_log(path,formal):
    if formal:
        return io.BufferedReader(_LogInput(path))
    return open(path,'rb')


def receipt(stream):
    if stream is not None:
        s=stream.raw
        return dict(method='sendfile' if s.pipe else 'read',requests=s.requests,
                    pipe_requests=s.pipe_reads,read_requests=s.requests-s.pipe_reads,
                    fallback_errno=s.fallback_errno,transferred=s.transferred,max_us=s.max_us,offset=stream.tell())
