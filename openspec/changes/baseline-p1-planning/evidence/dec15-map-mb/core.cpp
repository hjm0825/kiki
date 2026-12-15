// 只链接独立安装的 GP core。构造地图解析器不能直接生成的圆弧和插点规则。
#include <route_planner_core/planner.hpp>
#include <cassert>
#include <cmath>
#include <iostream>

using namespace gp_core;

struct Probe : Planner {
  void remember(const GeometryGraph &g, const std::vector<int> &indices) override {
    Planner::remember(g, indices);
    std::cout << " remember=";
    for (int i : indices) std::cout << g.nodes.at(i).id;
  }
};

Pose pose(double x, double y = 0, double yaw = 0) {
  Pose p;
  p.position.x = x;
  p.position.y = y;
  p.orientation.z = std::sin(yaw/2);
  p.orientation.w = std::cos(yaw/2);
  return p;
}

void node(GeometryGraph &g, Pose p) {
  Node n;
  n.id = 'A' + g.nodes.size();
  n.point = p.position;
  g.nodes.push_back(n);
}

void edge(GeometryGraph &g, int a, int b, double weight) {
  Edge e;
  e.start_id = g.nodes[a].id;
  e.end_id = g.nodes[b].id;
  e.start_node_id = a;
  e.end_node_id = b;
  e.id = e.start_id + e.end_id;
  e.weight = weight;
  e.type = 2;
  e.limit.direct = 108;
  e.limit.lanewidth = 3.5;
  g.edges.push_back(e);
}

void plan(const char *label, Probe &p, const GeometryGraph &g, int mode,
          Pose start, Pose goal, const char *expected) {
  RouteRequest req;
  req.plantype = mode;
  req.start = start;
  req.goal = goal;
  RouteResponse res;
  std::cout << label << " mode=" << mode;
  bool ok = p.route(req, g, res);
  std::string result;
  for (const auto &curve : res.routepath.curves)
    result += (result.empty() ? "" : " ") + curve.id + "/" + std::to_string(curve.limit.direct);
  if (!ok) result = p.current_fault_.label();
  std::cout << " result=" << result << std::endl;
  assert(result.find(expected) != std::string::npos);
}

int main() {
  Probe p;
  GeometryGraph g;
  for (int x : {0,10,20}) node(g,pose(x));
  edge(g,0,1,10);
  edge(g,1,2,10);
  plan("no_park",p,g,12,pose(0),pose(20),"2009");
  g.nodes[1].name = "park";
  plan("one_park",p,g,12,pose(0),pose(20),"AB/3");
  for (int x : {5,15,500}) {
    auto copy = g;
    p.obs_points_ = {Geolib::Point(x,0)};
    assert(p.updatepointcloudobstacle(copy,{},pose(0)));
    for (int i : {0,1}) {
      std::cout << "obstacle_x=" << x << " " << copy.edges[i].id << " "
                << g.edges[i].weight << "->" << copy.edges[i].weight << "\n";
      assert(copy.edges[i].weight == (x == 5+10*i ? 1e13 : 10.));
    }
  }
  Probe rule;
  rule.replanRulers_ = {{"AB","BC","missing"}};
  plan("missing_rule",rule,g,10,pose(0),pose(20),"7002");
  rule.replanRulers_.clear();
  plan("history_after_failure",rule,g,11,pose(0),pose(20),"AB/3 BC/3");
  node(g,pose(10,5));
  edge(g,0,3,12);
  edge(g,3,2,12);
  plan("direct",rule,g,10,pose(0),pose(20),"AB/3 BC/3");
  rule.replanRulers_ = {{"AB","BC","D"}};
  plan("via_D",rule,g,10,pose(0),pose(20),"AD/3 DC/3");
  GeometryGraph arc;
  node(arc,pose(10,0));
  node(arc,pose(0,10));
  edge(arc,0,1,5*M_PI);
  arc.edges.front().type = 3;
  arc.edges.front().params = {0,0,10};
  plan("arc_ccw",p,arc,10,pose(10,0,M_PI/2),pose(0,10),"AB/3");
  std::swap(arc.nodes[0].point,arc.nodes[1].point);
  arc.edges.front().params[2] = -10;
  plan("arc_cw",p,arc,10,pose(0,10,0),pose(10,0),"AB/3");
}
