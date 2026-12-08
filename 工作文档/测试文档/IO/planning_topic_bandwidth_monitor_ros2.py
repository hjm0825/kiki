#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Monitor ROS 2 topic payload bandwidth for the planning nodes.

The reported byte count is the serialized ROS message payload size.  It does
not include DDS/RTPS, UDP/TCP, IP or Ethernet overhead, and therefore is not a
replacement for an operating-system network monitor.
"""

import argparse
import csv
import os
import sys
import threading
import time

import rclpy
from rclpy.executors import ExternalShutdownException, SingleThreadedExecutor
from rclpy.node import Node
from rclpy.qos import (
    DurabilityPolicy,
    HistoryPolicy,
    QoSProfile,
    ReliabilityPolicy,
)
from rclpy.serialization import serialize_message
from rosidl_runtime_py.utilities import get_message


SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_CSV_PATH = os.path.join(SCRIPT_DIR, "planning_topic_bandwidth.csv")

DEFAULT_NODES = (
    "move_base",
    "local_path_planner",
    "route_planner",
)

SKIP_TOPICS_DEFAULT = (
    "/rosout",
    "/parameter_events",
    "/clock",
)


class TopicStats:
    """Thread-safe byte/message counters for one topic."""

    def __init__(self):
        self.total_bytes = 0
        self.total_msgs = 0
        self.last_bytes = 0
        self.last_msgs = 0
        self.last_time = time.monotonic()
        self.lock = threading.Lock()

    def add_serialized(self, raw_message):
        try:
            size = len(raw_message)
        except TypeError:
            size = 0
        with self.lock:
            self.total_bytes += size
            self.total_msgs += 1

    def add_typed(self, message):
        try:
            size = len(serialize_message(message))
        except Exception:
            size = 0
        with self.lock:
            self.total_bytes += size
            self.total_msgs += 1

    def reset(self):
        """Clear warm-up data and reset both live-rate and summary baselines."""
        now = time.monotonic()
        with self.lock:
            self.total_bytes = 0
            self.total_msgs = 0
            self.last_bytes = 0
            self.last_msgs = 0
            self.last_time = now

    def snapshot_rate(self):
        """Return byte/s, Hz, total bytes and total messages since last reset."""
        now = time.monotonic()
        with self.lock:
            total_bytes = self.total_bytes
            total_msgs = self.total_msgs
            elapsed = max(now - self.last_time, 1e-9)
            byte_rate = (total_bytes - self.last_bytes) / elapsed
            hz = (total_msgs - self.last_msgs) / elapsed
            self.last_bytes = total_bytes
            self.last_msgs = total_msgs
            self.last_time = now
        return byte_rate, hz, total_bytes, total_msgs

    def average(self, elapsed):
        with self.lock:
            total_bytes = self.total_bytes
            total_msgs = self.total_msgs
        elapsed = max(elapsed, 1e-9)
        return (
            total_bytes / elapsed,
            total_msgs / elapsed,
            total_bytes,
            total_msgs,
        )


def fully_qualified_node_name(name, namespace):
    namespace = namespace or "/"
    if not namespace.startswith("/"):
        namespace = "/" + namespace
    if namespace != "/":
        namespace = namespace.rstrip("/")
    return (namespace + "/" + name) if namespace != "/" else ("/" + name)


def wait_for_requested_nodes(node, executor, requested, timeout):
    """Resolve requested names to (name, namespace, full_name)."""
    deadline = time.monotonic() + timeout
    online = []
    while rclpy.ok():
        online = node.get_node_names_and_namespaces()
        online_full_names = [
            fully_qualified_node_name(name, namespace)
            for name, namespace in online
        ]
        online_short_names = [name for name, _namespace in online]
        all_found = True
        for requested_name in requested:
            requested_full = (
                requested_name
                if requested_name.startswith("/")
                else "/" + requested_name
            )
            requested_short = requested_full.rstrip("/").split("/")[-1]
            if (
                requested_full not in online_full_names
                and requested_short not in online_short_names
            ):
                all_found = False
                break
        if all_found or time.monotonic() >= deadline:
            break
        # Always use the executor which owns this node.  Calling the module-level
        # rclpy.spin_once(node) here may move the node to the global executor;
        # the later subscription callbacks would then never be serviced by our
        # local executor on some ROS 2 distributions (including Humble).
        executor.spin_once(timeout_sec=0.1)

    resolved = []
    missing = []
    for requested_name in requested:
        requested_full = requested_name
        if not requested_full.startswith("/"):
            requested_full = "/" + requested_full
        requested_short = requested_full.rstrip("/").split("/")[-1]

        exact = []
        short_matches = []
        for node_name, namespace in online:
            full_name = fully_qualified_node_name(node_name, namespace)
            item = (node_name, namespace, full_name)
            if full_name == requested_full:
                exact.append(item)
            elif node_name == requested_short:
                short_matches.append(item)

        candidates = exact if exact else short_matches
        if len(candidates) == 1:
            resolved.append(candidates[0])
        elif len(candidates) > 1:
            candidates.sort(key=lambda item: item[2])
            node.get_logger().warning(
                "节点 '%s' 匹配多个实例: %s；选用 %s"
                % (
                    requested_name,
                    ", ".join(item[2] for item in candidates),
                    candidates[0][2],
                )
            )
            resolved.append(candidates[0])
        else:
            missing.append(requested_name)

    if missing:
        node.get_logger().warning("未找到节点: %s" % ", ".join(missing))
        node.get_logger().info(
            "当前在线节点: %s"
            % ", ".join(
                sorted(fully_qualified_node_name(name, ns) for name, ns in online)
            )
        )
    return resolved


def get_node_pub_sub(node, node_name, namespace):
    """Return topic/type maps for one ROS 2 node."""
    publishers = node.get_publisher_names_and_types_by_node(
        node_name, namespace
    )
    subscribers = node.get_subscriber_names_and_types_by_node(
        node_name, namespace
    )
    pub_map = {topic: list(types) for topic, types in publishers}
    sub_map = {topic: list(types) for topic, types in subscribers}
    return pub_map, sub_map


def choose_monitor_qos(node, topic):
    """Choose a broadly compatible QoS for observing current traffic."""
    durability = DurabilityPolicy.VOLATILE
    try:
        publisher_info = node.get_publishers_info_by_topic(topic)
        if publisher_info and all(
            info.qos_profile.durability == DurabilityPolicy.TRANSIENT_LOCAL
            for info in publisher_info
        ):
            durability = DurabilityPolicy.TRANSIENT_LOCAL
    except Exception as exc:
        node.get_logger().warning(
            "读取话题 %s 的 QoS 失败，将使用通用 QoS: %s" % (topic, exc)
        )

    # BEST_EFFORT reader can match both RELIABLE and BEST_EFFORT writers.
    return QoSProfile(
        history=HistoryPolicy.KEEP_LAST,
        depth=100,
        reliability=ReliabilityPolicy.BEST_EFFORT,
        durability=durability,
    )


def create_monitor_subscription(node, topic, type_names, stats):
    if not type_names:
        raise RuntimeError("没有发现消息类型")
    if len(type_names) > 1:
        node.get_logger().warning(
            "话题 %s 声明了多个类型 %s；使用第一个"
            % (topic, ", ".join(type_names))
        )
    type_name = type_names[0]
    message_type = get_message(type_name)
    qos = choose_monitor_qos(node, topic)

    # Newer rclpy versions can deliver serialized bytes directly.  The typed
    # fallback keeps the script usable on older ROS 2 distributions.
    try:
        subscription = node.create_subscription(
            message_type,
            topic,
            stats.add_serialized,
            qos,
            raw=True,
        )
        mode = "raw"
    except TypeError:
        subscription = node.create_subscription(
            message_type,
            topic,
            stats.add_typed,
            qos,
        )
        mode = "typed"
    return subscription, type_name, mode


def format_bandwidth(byte_rate):
    value = byte_rate / 1024.0
    if value < 1024.0:
        return "%7.2f KB/s" % value
    return "%7.2f MB/s" % (value / 1024.0)


def format_size(byte_count):
    value = byte_count / 1024.0
    if value < 1024.0:
        return "%7.2f KB" % value
    if value < 1024.0 * 1024.0:
        return "%7.2f MB" % (value / 1024.0)
    return "%7.2f GB" % (value / (1024.0 * 1024.0))


def topic_column_width(topics):
    return max([len(topic) for topic in topics] + [5])


def print_node_table(node_name, info, get_values):
    """Print one node and return totals plus CSV detail rows."""
    topics = info["pub"] + info["sub"]
    width = topic_column_width(topics)
    detail_rows = []
    totals = {}

    print("\n## %s" % node_name)
    for direction, label in (("pub", "PUB"), ("sub", "SUB")):
        direction_topics = info[direction]
        print("  [%s] %s (%d)" % (label, "发布" if label == "PUB" else "订阅", len(direction_topics)))
        total_rate = 0.0
        total_bytes = 0
        if not direction_topics:
            print("    (无)")
        else:
            print(
                "    %-*s  %8s  %12s  %12s  %8s"
                % (width, "Topic", "Hz", "Bandwidth", "Total", "Msgs")
            )
            print("    " + "-" * (width + 54))
            for topic in direction_topics:
                hz, byte_rate, byte_count, msg_count = get_values(topic)
                print(
                    "    %-*s  %8.2f  %12s  %12s  %8d"
                    % (
                        width,
                        topic,
                        hz,
                        format_bandwidth(byte_rate),
                        format_size(byte_count),
                        msg_count,
                    )
                )
                total_rate += byte_rate
                total_bytes += byte_count
                detail_rows.append(
                    {
                        "node": node_name,
                        "direction": label,
                        "topic": topic,
                        "type": info["types"].get(topic, ""),
                        "hz": hz,
                        "byte_rate": byte_rate,
                        "total_bytes": byte_count,
                        "total_msgs": msg_count,
                    }
                )
            print(
                "    >> %s合计  %s  (累计 %s)"
                % (
                    label,
                    format_bandwidth(total_rate).strip(),
                    format_size(total_bytes).strip(),
                )
            )
        totals[direction] = (total_rate, total_bytes)

    return totals, detail_rows


def print_live_summary(node_topics, stats, all_topics, elapsed, round_number):
    rates = {topic: topic_stats.snapshot_rate() for topic, topic_stats in stats.items()}

    def live_values(topic):
        byte_rate, hz, total_bytes, total_msgs = rates[topic]
        return hz, byte_rate, total_bytes, total_msgs

    print("\n" + "=" * 88)
    print(
        " [%s] elapsed %.1fs  round #%d"
        % (time.strftime("%Y-%m-%d %H:%M:%S"), elapsed, round_number)
    )
    print("=" * 88)
    for node_name, info in node_topics.items():
        print_node_table(node_name, info, live_values)
    unique_rate = sum(rates[topic][0] for topic in all_topics)
    print("\n" + "-" * 88)
    print(" 唯一话题总带宽(去重参考): %s" % format_bandwidth(unique_rate).strip())
    print("-" * 88)
    print(" Ctrl-C 结束并输出最终汇总与 CSV")
    sys.stdout.flush()


def build_final_summary(node_topics, stats, all_topics, elapsed):
    def average_values(topic):
        byte_rate, hz, total_bytes, total_msgs = stats[topic].average(elapsed)
        return hz, byte_rate, total_bytes, total_msgs

    print("\n" + "=" * 88)
    print(
        " 最终汇总 (有效采样 %.1fs)  %s"
        % (elapsed, time.strftime("%Y-%m-%d %H:%M:%S"))
    )
    print("=" * 88)

    detail_rows = []
    node_rows = []
    for node_name, info in node_topics.items():
        totals, rows = print_node_table(node_name, info, average_values)
        detail_rows.extend(rows)
        node_rows.append(
            {
                "node": node_name,
                "pub_count": len(info["pub"]),
                "sub_count": len(info["sub"]),
                "pub_rate": totals["pub"][0],
                "sub_rate": totals["sub"][0],
                "pub_bytes": totals["pub"][1],
                "sub_bytes": totals["sub"][1],
            }
        )

    unique_rate = 0.0
    unique_bytes = 0
    for topic in all_topics:
        byte_rate, _hz, total_bytes, _total_msgs = stats[topic].average(elapsed)
        unique_rate += byte_rate
        unique_bytes += total_bytes

    print("\n" + "-" * 88)
    print(
        " 唯一话题总带宽(去重参考): %s  (累计 %s)"
        % (
            format_bandwidth(unique_rate).strip(),
            format_size(unique_bytes).strip(),
        )
    )
    print("=" * 88)
    return detail_rows, node_rows, unique_rate, unique_bytes


def write_csv(path, detail_rows, node_rows, elapsed, unique_rate, unique_bytes):
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)

    with open(path, "w", newline="", encoding="utf-8-sig") as output:
        writer = csv.writer(output)
        writer.writerow(
            [
                "# generated_at",
                time.strftime("%Y-%m-%d %H:%M:%S"),
                "effective_sample_seconds",
                "%.3f" % elapsed,
            ]
        )
        writer.writerow(
            [
                "# byte counts are serialized ROS message payload only; "
                "DDS/network overhead is excluded"
            ]
        )
        writer.writerow([])
        writer.writerow(
            [
                "node",
                "direction",
                "topic",
                "message_type",
                "avg_hz",
                "avg_bandwidth",
                "total_size",
                "total_bytes",
                "total_messages",
            ]
        )
        for row in detail_rows:
            writer.writerow(
                [
                    row["node"],
                    row["direction"],
                    row["topic"],
                    row["type"],
                    "%.3f" % row["hz"],
                    format_bandwidth(row["byte_rate"]).strip(),
                    format_size(row["total_bytes"]).strip(),
                    row["total_bytes"],
                    row["total_msgs"],
                ]
            )

        writer.writerow([])
        writer.writerow(
            [
                "node",
                "pub_topic_count",
                "sub_topic_count",
                "pub_avg_bandwidth",
                "sub_avg_bandwidth",
                "pub_total_size",
                "sub_total_size",
            ]
        )
        for row in node_rows:
            writer.writerow(
                [
                    row["node"],
                    row["pub_count"],
                    row["sub_count"],
                    format_bandwidth(row["pub_rate"]).strip(),
                    format_bandwidth(row["sub_rate"]).strip(),
                    format_size(row["pub_bytes"]).strip(),
                    format_size(row["sub_bytes"]).strip(),
                ]
            )

        writer.writerow([])
        writer.writerow(
            [
                "unique_topic_avg_bandwidth",
                format_bandwidth(unique_rate).strip(),
                "unique_topic_total_size",
                format_size(unique_bytes).strip(),
                "unique_topic_total_bytes",
                unique_bytes,
            ]
        )


def spin_for(executor, seconds):
    deadline = time.monotonic() + max(seconds, 0.0)
    while rclpy.ok() and time.monotonic() < deadline:
        executor.spin_once(timeout_sec=min(0.1, max(deadline - time.monotonic(), 0.0)))


def parse_args():
    parser = argparse.ArgumentParser(
        description="统计 ROS2 规划节点发布/订阅话题的消息频率与有效载荷带宽"
    )
    parser.add_argument(
        "--nodes",
        nargs="+",
        default=list(DEFAULT_NODES),
        help="节点名列表，可使用完整命名空间（默认: %(default)s）",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=60.0,
        help="有效采样时长，秒；0 表示持续运行（默认: %(default)s）",
    )
    parser.add_argument(
        "--interval",
        type=float,
        default=2.0,
        help="终端实时输出间隔，秒（默认: %(default)s）",
    )
    parser.add_argument(
        "--warmup",
        type=float,
        default=2.0,
        help="建立订阅的预热时间，不计入结果（默认: %(default)s）",
    )
    parser.add_argument(
        "--discovery-timeout",
        type=float,
        default=5.0,
        help="等待 ROS2 graph 发现节点的最长时间（默认: %(default)s）",
    )
    parser.add_argument(
        "--exclude-tf",
        action="store_true",
        help="忽略 /tf 与 /tf_static",
    )
    parser.add_argument(
        "--csv",
        default=DEFAULT_CSV_PATH,
        help="CSV 路径（默认: 脚本目录/planning_topic_bandwidth.csv）",
    )
    parser.add_argument("--no-csv", action="store_true", help="不生成 CSV")
    args = parser.parse_args()
    if args.duration < 0:
        parser.error("--duration 不能小于 0")
    if args.interval <= 0:
        parser.error("--interval 必须大于 0")
    if args.warmup < 0:
        parser.error("--warmup 不能小于 0")
    if args.discovery_timeout < 0:
        parser.error("--discovery-timeout 不能小于 0")
    return args


def main():
    args = parse_args()
    rclpy.init()
    monitor = Node("planning_topic_bandwidth_monitor")
    executor = SingleThreadedExecutor()
    executor.add_node(monitor)
    subscriptions = []
    sample_started = False
    start_time = time.monotonic()

    try:
        resolved = wait_for_requested_nodes(
            monitor, executor, args.nodes, args.discovery_timeout
        )
        if not resolved:
            monitor.get_logger().error("没有找到任何待监控规划节点")
            return 1

        skip_topics = set(SKIP_TOPICS_DEFAULT)
        if args.exclude_tf:
            skip_topics.update(("/tf", "/tf_static"))

        node_topics = {}
        all_topic_types = {}
        for node_name, namespace, full_name in resolved:
            try:
                pub_map, sub_map = get_node_pub_sub(
                    monitor, node_name, namespace
                )
            except Exception as exc:
                monitor.get_logger().error(
                    "查询节点 %s 失败: %s" % (full_name, exc)
                )
                continue

            pub_map = {
                topic: types
                for topic, types in pub_map.items()
                if topic not in skip_topics
            }
            sub_map = {
                topic: types
                for topic, types in sub_map.items()
                if topic not in skip_topics
            }
            for topic, types in list(pub_map.items()) + list(sub_map.items()):
                if topic not in all_topic_types:
                    all_topic_types[topic] = types
                elif all_topic_types[topic] != types:
                    monitor.get_logger().warning(
                        "话题 %s 的类型声明不一致: %s / %s"
                        % (topic, all_topic_types[topic], types)
                    )

            combined_types = {}
            for topic, types in list(pub_map.items()) + list(sub_map.items()):
                combined_types[topic] = ",".join(types)
            node_topics[full_name] = {
                "pub": sorted(pub_map),
                "sub": sorted(sub_map),
                "types": combined_types,
            }

        if not all_topic_types:
            monitor.get_logger().error("选定节点没有可监控的话题")
            return 1

        stats = {topic: TopicStats() for topic in all_topic_types}
        subscription_modes = {"raw": 0, "typed": 0}
        failed_topics = []
        for topic in sorted(all_topic_types):
            try:
                subscription, type_name, mode = create_monitor_subscription(
                    monitor, topic, all_topic_types[topic], stats[topic]
                )
                subscriptions.append(subscription)
                subscription_modes[mode] += 1
                monitor.get_logger().debug(
                    "监控 %s [%s]，模式=%s" % (topic, type_name, mode)
                )
            except Exception as exc:
                failed_topics.append(topic)
                monitor.get_logger().warning(
                    "无法订阅 %s (%s): %s"
                    % (topic, ",".join(all_topic_types[topic]), exc)
                )

        if len(failed_topics) == len(all_topic_types):
            monitor.get_logger().error("所有话题都订阅失败，无法统计")
            return 1

        print("=" * 88)
        print(" ROS2 规划节点话题带宽监控")
        print(" 节点: %s" % ", ".join(node_topics))
        print(
            " 唯一话题: %d  |  订阅成功: %d  |  失败: %d"
            % (len(all_topic_types), len(subscriptions), len(failed_topics))
        )
        print(
            " 序列化模式: raw=%d, typed=%d  |  刷新: %.1fs  |  采样: %s"
            % (
                subscription_modes["raw"],
                subscription_modes["typed"],
                args.interval,
                ("%.1fs" % args.duration) if args.duration > 0 else "持续",
            )
        )
        print(
            " CSV: %s"
            % ("关闭" if args.no_csv else os.path.abspath(args.csv))
        )
        print("=" * 88)
        for full_name, info in node_topics.items():
            print("\n[%s]" % full_name)
            print("  PUB (%d): %s" % (len(info["pub"]), ", ".join(info["pub"]) or "-"))
            print("  SUB (%d): %s" % (len(info["sub"]), ", ".join(info["sub"]) or "-"))

        if args.warmup > 0:
            monitor.get_logger().info(
                "预热 %.1fs 以建立订阅；预热数据不会计入结果" % args.warmup
            )
            spin_for(executor, args.warmup)
        for topic_stats in stats.values():
            topic_stats.reset()

        start_time = time.monotonic()
        sample_started = True
        next_report = start_time + args.interval
        round_number = 0
        while rclpy.ok():
            now = time.monotonic()
            elapsed = now - start_time
            if args.duration > 0 and elapsed >= args.duration:
                break

            timeout = min(0.1, max(next_report - now, 0.0))
            if args.duration > 0:
                timeout = min(timeout, max(args.duration - elapsed, 0.0))
            executor.spin_once(timeout_sec=timeout)

            now = time.monotonic()
            elapsed = now - start_time
            if now >= next_report:
                round_number += 1
                print_live_summary(
                    node_topics, stats, sorted(all_topic_types), elapsed, round_number
                )
                next_report += args.interval
                if next_report <= now:
                    next_report = now + args.interval

    except (KeyboardInterrupt, ExternalShutdownException):
        print("\n收到 Ctrl-C，正在生成最终汇总...")
    finally:
        if sample_started:
            elapsed = max(time.monotonic() - start_time, 1e-9)
            detail_rows, node_rows, unique_rate, unique_bytes = build_final_summary(
                node_topics, stats, sorted(all_topic_types), elapsed
            )
            if not args.no_csv and args.csv:
                csv_path = os.path.abspath(args.csv)
                try:
                    write_csv(
                        csv_path,
                        detail_rows,
                        node_rows,
                        elapsed,
                        unique_rate,
                        unique_bytes,
                    )
                    print("\nCSV 已写入: %s" % csv_path)
                except Exception as exc:
                    print("\nCSV 写入失败: %s" % exc, file=sys.stderr)

        subscriptions.clear()
        try:
            executor.remove_node(monitor)
        except Exception:
            pass
        monitor.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()

    print("完成。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
