"""3943 独立诊断。原观测与退出后新建的本机 ROS 上下文逐通道对照，不写正式副本。"""
from types import SimpleNamespace
from time import monotonic_ns

import representative_lp_restart as lp
from formal import require


def compare(old, primary, fresh):
    """旧 PID 已由调用方的 pidfd 证实退出。新图完整且旧图只可多出已确认退出的旧端点。"""
    if not lp.generation(old) or not lp.generation(fresh,old) or set(primary)!=set(old):
        return False
    for topic in old:
        if len(set(primary[topic]))!=len(primary[topic]):
            return False
        if not set(fresh[topic]) <= set(primary[topic]) <= set(old[topic]+fresh[topic]):
            return False
    return True


class Witness:
    """第二个只读端点查询与参数回读节点。不得替代 P1、回放、正式时序或运动证据。"""
    def __init__(self, domain, receipt):
        import rclpy
        from rclpy.node import Node
        from rclpy.context import Context
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.signals import SignalHandlerOptions
        require(receipt.get('pidfd_exit') is True and type(receipt['old_pid']) is int
                and receipt['old_pid']>1, '旧 LP 未证实退出')
        self.receipt=receipt
        self.ctx=Context()
        self.ex=self.node=None
        start=monotonic_ns()
        try:
            rclpy.init(args=[],context=self.ctx,domain_id=domain,
                       signal_handler_options=SignalHandlerOptions.NO)
            self.node=Node('q28_lp_generation_review',context=self.ctx,
                           start_parameter_services=False,enable_rosout=False)
            self.ex=SingleThreadedExecutor(context=self.ctx)
            self.ex.add_node(self.node)
            self.init_ms=(monotonic_ns()-start)/1e6
        except BaseException:
            self.close()
            raise

    def check(self, primary, handle):
        require(self.receipt['old_pid']!=handle.child.pid, '进程身份重复')
        for _ in range(4):
            self.ex.spin_once(timeout_sec=0.)
        fresh=lp.endpoints(self.node)
        old_view=lp.endpoints(primary.node)
        if not compare(handle.before,old_view,fresh):
            return None,old_view,fresh
        # 完整复用现有的原生代次、实参、进程、命令、摘要和二进制核验。
        proof=handle.readback(SimpleNamespace(root=primary.root,node=self.node))
        if proof:
            require(proof['after']==fresh and
                    compare(handle.before,lp.endpoints(primary.node),proof['after']),
                    '回读期间原始图变化或出现其他端点')
        return proof,old_view,fresh

    def close(self):
        import rclpy
        if self.ex is not None:
            self.ex.shutdown()
            self.ex=None
        if self.node is not None:
            self.node.destroy_node()
            self.node=None
        if self.ctx.ok():
            rclpy.shutdown(context=self.ctx)
