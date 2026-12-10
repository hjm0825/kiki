#!/bin/bash
##############################################################################
# record_topics.sh
# 录制 local_path_planner 规划接口所需的全部输入/输出 topic
# 支持开机自启动、后台持续录制、定时清理历史 bag 包
#
# 配置项 (可通过环境变量或修改下方默认值):
#   BAG_DIR          - bag 文件存储目录 (默认: /home/bag_records)
#   BAG_MAX_AGE_DAYS - bag 文件保留天数 (默认: 7)
#   CLEANUP_INTERVAL - 清理检查间隔秒数 (默认: 3600, 即1小时)
#   BAG_SPLIT_DURATION - 单个bag文件最大时长秒数 (默认: 300, 即5分钟)
#   ROS_SETUP        - ROS2 环境 setup.bash 路径
#
# 开机自启动安装:
#   sudo ./record_topics.sh --install
#
# 卸载自启动:
#   sudo ./record_topics.sh --uninstall
#
# 手动运行:
#   ./record_topics.sh
#
# 分类说明:
#   必须   - 缺少将导致规划无法运行
#   建议   - 缺少会影响规划质量或功能完整性
#   可选   - 辅助功能，缺少不影响核心规划
##############################################################################

# ========================= 可配置参数 =========================
BAG_DIR="${BAG_DIR:-/home/bag_records}"
BAG_MAX_AGE_DAYS="${BAG_MAX_AGE_DAYS:-7}"
CLEANUP_INTERVAL="${CLEANUP_INTERVAL:-3600}"
BAG_SPLIT_DURATION="${BAG_SPLIT_DURATION:-300}"
ROS_SETUP="${ROS_SETUP:-/opt/ros/humble/setup.bash}"
SCRIPT_PATH="$(readlink -f "$0")"
SERVICE_NAME="local_planner_record"

# ========================= 安装/卸载 systemd 服务 =========================
install_service() {
    cat > /etc/systemd/system/${SERVICE_NAME}.service <<EOF
[Unit]
Description=Local Planner Topic Recorder
After=network.target

[Service]
Type=simple
Environment="BAG_DIR=${BAG_DIR}"
Environment="BAG_MAX_AGE_DAYS=${BAG_MAX_AGE_DAYS}"
Environment="CLEANUP_INTERVAL=${CLEANUP_INTERVAL}"
Environment="BAG_SPLIT_DURATION=${BAG_SPLIT_DURATION}"
Environment="ROS_SETUP=${ROS_SETUP}"
ExecStart=/bin/bash ${SCRIPT_PATH}
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
EOF

    systemctl daemon-reload
    systemctl enable ${SERVICE_NAME}.service
    systemctl start ${SERVICE_NAME}.service
    echo "[INFO] 服务已安装并启动: ${SERVICE_NAME}.service"
    echo "[INFO] 查看状态: systemctl status ${SERVICE_NAME}"
    echo "[INFO] 查看日志: journalctl -u ${SERVICE_NAME} -f"
    exit 0
}

uninstall_service() {
    systemctl stop ${SERVICE_NAME}.service 2>/dev/null
    systemctl disable ${SERVICE_NAME}.service 2>/dev/null
    rm -f /etc/systemd/system/${SERVICE_NAME}.service
    systemctl daemon-reload
    echo "[INFO] 服务已卸载: ${SERVICE_NAME}.service"
    exit 0
}

# 处理命令行参数
case "${1}" in
    --install)   install_service ;;
    --uninstall) uninstall_service ;;
esac

# ========================= 初始化 =========================
# 加载 ROS2 环境
if [ -f "${ROS_SETUP}" ]; then
    source "${ROS_SETUP}"
fi
# 如果有工作空间 overlay，也加载
if [ -f "${BAG_DIR}/../install/setup.bash" ]; then
    source "${BAG_DIR}/../install/setup.bash"
fi

mkdir -p "${BAG_DIR}"

echo "======================================"
echo " local_path_planner topic 录制服务"
echo " 存储目录:     ${BAG_DIR}"
echo " 保留天数:     ${BAG_MAX_AGE_DAYS}"
echo " 清理间隔:     ${CLEANUP_INTERVAL}s"
echo " 单bag时长:    ${BAG_SPLIT_DURATION}s"
echo "======================================"

# ========================= 定时清理函数 =========================
cleanup_old_bags() {
    local deleted_count=0
    while IFS= read -r -d '' bag_entry; do
        rm -rf "${bag_entry}"
        deleted_count=$((deleted_count + 1))
    done < <(find "${BAG_DIR}" -maxdepth 1 -name "local_planner_*" -mtime +${BAG_MAX_AGE_DAYS} -print0 2>/dev/null)

    if [ ${deleted_count} -gt 0 ]; then
        echo "[$(date '+%Y-%m-%d %H:%M:%S')] 清理完成: 删除 ${deleted_count} 个过期 bag (超过 ${BAG_MAX_AGE_DAYS} 天)"
    fi
}

# 后台清理进程
cleanup_loop() {
    while true; do
        sleep "${CLEANUP_INTERVAL}"
        cleanup_old_bags
    done
}

# 启动前先清理一次
cleanup_old_bags

# 启动后台清理进程
cleanup_loop &
CLEANUP_PID=$!

# 捕获退出信号，清理后台进程
trap "echo '[INFO] 停止录制...'; kill ${CLEANUP_PID} 2>/dev/null; exit 0" SIGINT SIGTERM

# ========================= 主循环: 持续录制 =========================
while true; do
    BAG_NAME="local_planner_$(date +%Y%m%d_%H%M%S)"
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] 开始录制: ${BAG_DIR}/${BAG_NAME}"

    # 话题列表（按分类顺序，与原始脚本完全一致）
    # ======================= 输入 TOPICS =======================
    # ---------- 核心输入 (必须) ----------
    # 规划任务输入：包含 robot_pose, nav_limit, curve 等
    # 决策器输出：触发 computeVelocityCommands
    # 窄通道识别输出：包含安全中心线和可通行状态
    # 里程计：提供机器人速度信息
    # 占用栅格地图：障碍物检测核心数据
    # ---------- 传感器输入 (建议) ----------
    # 点云数据：用于近距离障碍物检测
    # 底盘信息：提供车辆状态(转向角等)
    # 高精度定位
    # 底盘状态
    # ---------- 控制/状态输入 (建议) ----------
    # 上层停车指令
    # 上层全部停车指令
    # 控制反馈
    # 故障诊断
    # ---------- 辅助输入 (可选) ----------
    # 定位类型
    # 雨量传感器
    # 足迹切换
    # 安全停车距离
    # 横向偏差切换
    # 障碍物变更
    # ======================= 输出 TOPICS =======================
    # ---------- 核心输出 (必须) ----------
    # 规划结果：返回给 move_base
    # 轨迹信息：发送给 trajectory_controller
    # ---------- 状态输出 (建议) ----------
    # 控制状态
    # 导航错误码
    # 障碍物信息
    # 转向灯控制
    # 是否允许继续导航
    # ---------- 可视化输出 (可选，用于 RViz 调试) ----------
    # 预测轨迹
    # 拖挂车足迹
    # 机器人足迹
    # DWA 全局路径可视化
    # 候选路径可视化1
    # 候选路径可视化2
    # 窄通道原始安全中心线、融合静态路径和原始任务路径
    ros2 bag record \
      -o "${BAG_DIR}/${BAG_NAME}" \
      -d "${BAG_SPLIT_DURATION}" \
      /rosout \
      /parameter_events \
      /local_planner/planning_input \
      /local_planner/decider_output \
      /local_decision/local_decision_frame \
      /perception/prediction/objects \
      /odom \
      /occupancy_grid \
      /segmented_cloud_pure \
      /chassis_info \
      /pose \
      /chassis/state \
      /up_control_stop \
      /up_control_stop_all \
      /control_feedback \
      /trouble/diagnose \
      /locate_type \
      /rain/gauge \
      /footprint_switch \
      /stop_distance \
      /cte_switch \
      /change_obs \
      /local_planner/planning_result \
      /trajectory_infos \
      /local_planner/dynamic_decision_trajectory \
      /local_planner/debug/dynamic_decision_trajectory \
      /local_planner/debug/dynamic_decision_status \
      /control_state \
      /nav/obstacle_info \
      /turn_light \
      /nav/allow_continue_nav \
      /control/predicted_trajectory \
      /tractor_trailer/foot_print \
      /foot_print \
      /dwa/global_plan \
      /planner/best_path_tmp1 \
      /planner/best_path_tmp2 \
      /local_planner/narrow_safe_centerline \
      /local_planner/narrow_fused_static_plan \
      /local_planner/narrow_exit_transition \
      /local_planner/narrow_route_plan

    echo "[$(date '+%Y-%m-%d %H:%M:%S')] 录制中断，5秒后重启..."
    sleep 5
done
