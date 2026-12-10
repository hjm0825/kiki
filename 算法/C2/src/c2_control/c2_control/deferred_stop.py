"""Defer process stop until the current single-threaded callback has returned."""

import signal

import rclpy


class DeferredStopSignals:
    """Use with rclpy.init(signal_handler_options=SignalHandlerOptions.NO).

    Signal callbacks only request exit: raising inside a generated ROS message
    converter can replace KeyboardInterrupt with a misleading RuntimeError.
    The existing launch owner still handles callbacks that fail to return.
    """

    def __init__(self):
        self.requested = False
        self._previous = {}

    def _request(self, signum, frame):
        self.requested = True

    def __enter__(self):
        try:
            for signum in (signal.SIGINT, signal.SIGTERM):
                self._previous[signum] = signal.signal(signum, self._request)
        except BaseException:
            self.__exit__(None, None, None)
            raise
        return self

    def __exit__(self, exc_type, exc, traceback):
        for signum, handler in self._previous.items():
            signal.signal(signum, handler)
        self._previous.clear()

    def spin(self, node):
        # Same global single-threaded executor as rclpy.spin; no second executor.
        executor = rclpy.get_global_executor()
        executor.add_node(node)
        try:
            while not self.requested and executor.context.ok():
                executor.spin_once(timeout_sec=0.1)
        finally:
            executor.remove_node(node)
