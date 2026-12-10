#pragma once
#include <route_planner_core/dji.hpp>
#include <utility>
#include <vector>

namespace gp_core {

class TspSearch {
public:
    // mode 0/1/2/3 依次为自由、固定起点、固定终点、固定首尾；type 1 计算闭环。
    std::vector<int> findShortestPath(std::vector<int> points, int mode = 1, int type = 0);
    double getlength(std::vector<std::pair<int, int>> points, int type = 0);
    bool extenedpth();

    std::vector<std::vector<double>> graph_;
    std::vector<std::pair<int, int>> indexpath_;
    std::vector<int> allpath_;
    std::vector<int> pathflag_;
    std::vector<int> pathid_;
    double path_length_;
    double E_, L_, AT_, T_;

protected:
    TspSearch(double iterations, AlgorithmLog log);
    ~TspSearch() = default;

private:
    virtual GraphSearch& solver() = 0;
    AlgorithmLog log_;
};

class tsp : public TspSearch {
public:
    explicit tsp(AlgorithmLog log = nullptr);
    explicit tsp(GeometryGraph map, AlgorithmLog log = nullptr);
    Dijkstra djiplanner_;
private:
    GraphSearch& solver() override { return djiplanner_; }
};

}  // namespace gp_core
