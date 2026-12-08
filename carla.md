启动命令
cd ~/planning_sim/vendor/carla-0.9.16

./CarlaUE4.sh -quality-level=Low -windowed -ResX=1280 -ResY=720 -nosound

cd /home/leador/planning_sim
./start_simulation.sh

## Fresh clone 后是否需要重新编译

**需要。** 新目录或新机器恢复时，应执行一次：

1. 安装相同系统依赖和 ROS2 Humble。
2. 下载并解压 CARLA 0.9.16 到 `vendor/carla-0.9.16/`。
3. 重建虚拟环境：

python3 -m venv --system-site-packages venv
venv/bin/python -m pip install 'carla==0.9.16'

4、重新构建 ROS2 工作区：
cd /home/leador/planning_sim/ws
source /opt/ros/humble/setup.bash
source ../venv/bin/activate
colcon build --symlink-install --parallel-workers 4

5、然后才能运行：
cd /home/leador/planning_sim
./start_simulation.sh