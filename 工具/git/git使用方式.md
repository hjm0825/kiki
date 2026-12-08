误上传回退
git reset --hard <目标commit_hash>
git push --force-with-lease origin 分支名称

上传方法
git clone
git checkout
git add .
git commit -m ""
git push
git pull

误回退修复
git reflog
会出现
abc1234 HEAD@{0}: reset: moving to HEAD~1  
def5678 HEAD@{1}: commit: ...

git reset --hard HEAD@{1}
或者git reset --hard def5678

git push --force

查commit号
git rev-parse 分支名 

同一仓库不同分支一起开发的worktree操作

cd /home/leador

# 只克隆一次主仓库，主目录使用 master
git clone --branch master \
  https://gitlabs.leador.com.cn/imd/robot/corefunction/planning/planning_sim.git \
  planning_sim

cd /home/leador/planning_sim

# 从远端开发分支建立本地分支及 A 工作目录
git worktree add --track -b fearture \
  ../planning_sim-A origin/fearture

# 从远端 fix 分支建立本地分支及 B 工作目录
git worktree add --track -b fix \
  ../planning_sim-B origin/fix

# 查看目录与分支对应关系
git worktree list

仿真仓库单独维护，仿真中的各子模块独立维护的工作模式

子模块分别上传
(
set -e
cd /home/leador/planning_sim-A

git -C ws/src/decision_planning push origin decision_planning_sim_feature
git -C ws/src/move_base push origin move_base_sim_feature
git -C ws/src/route_map_server push origin route_map_server_sim_feature
git -C ws/src/decider push origin decider_sim_feature
git -C ws/src/global_path_planner push origin route_planner_sim_feature
git -C ws/src/local_path_planner push origin local_path_planner_sim_feature
git -C ws/src/messages push origin sim_feature

git push origin fearture
)

仿真工程恢复
(
set -e

git fetch origin
git switch fearture
git pull --ff-only origin fearture

git submodule sync --recursive
git submodule update --init --recursive

git status --short
git submodule status
)


cd /home/leador/HuTools
git push origin hutools

仿真和子模块一起拉
git clone --branch fearture --recurse-submodules https://gitlabs.leador.com.cn/imd/robot/corefunction/planning/planning_sim.git

