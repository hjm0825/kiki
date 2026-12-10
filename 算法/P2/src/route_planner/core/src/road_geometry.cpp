#include <route_planner_core/road_geometry.hpp>
#include <algorithm>
#include <cmath>
#include <limits>
#include <stdexcept>
namespace gp_core {
namespace {
constexpr double kBlockedWeight = 10000000.0; // same threshold as Dijkstra
double distance(const Point& a, const Point& b) {return std::hypot(a.x-b.x,a.y-b.y);}
double positiveAngle(double a) {a=std::fmod(a,2*M_PI); return a<0?a+2*M_PI:a;}
Quaternion orientation(double yaw) {
  Quaternion q; q.z=std::sin(yaw/2);q.w=std::cos(yaw/2);return q;
}
}
RoadProjection projectRoad(const GeometryGraph& graph,
                           const Edge& edge, const Point& p) {
  if (edge.start_node_id >= graph.nodes.size() || edge.end_node_id >= graph.nodes.size())
    return {};
  return projectRoad(graph.nodes[edge.start_node_id].point, graph.nodes[edge.end_node_id].point,
                     edge.type, edge.limit, edge.params, PointSamples::view(edge.points), p);
}

RoadProjection projectRoad(const Point& a, const Point& b, int type, const NavLimit& limit,
                           const std::vector<double>& params, PointSamples samples, const Point& p) {
  RoadProjection best;
  if (!std::isfinite(p.x) || !std::isfinite(p.y) || !std::isfinite(limit.lanewidth) ||
      limit.lanewidth <= 0) return best;
  const double left = (limit.left_lanenum + 0.5) * limit.lanewidth;
  const double right = (limit.right_lanenum + 0.5) * limit.lanewidth;
  // Roundoff only (scaled by coordinates), not a configurable road expansion.
  const double eps=32*std::numeric_limits<double>::epsilon()*
      std::max({1.0,std::abs(p.x),std::abs(p.y),std::abs(a.x),std::abs(a.y),
                std::abs(b.x),std::abs(b.y),left,right});
  auto accept=[&](RoadProjection q,double lateral) {
    if(lateral < -right-eps || lateral > left+eps) return;
    q.distance=distance(p,q.point);q.valid=true;
    if(!best.valid || q.distance<best.distance) best=q;
  };
  if(type==3) {
    if(params.size()<3 || !std::isfinite(params[2]) || params[2]==0) return best;
    const double cx=params[0],cy=params[1],radius=std::abs(params[2]);
    const double sign=params[2]>0?1:-1;
    const double start=std::atan2(a.y-cy,a.x-cx),end=std::atan2(b.y-cy,b.x-cx);
    const double sweep=positiveAngle(sign*(end-start));
    if(sweep==0) return best; // ambiguous/degenerate full circles rejected by validation
    const double radial=std::hypot(p.x-cx,p.y-cy);
    if(radial==0) return best; // no unique radial projection
    const double theta=std::atan2(p.y-cy,p.x-cx);
    double delta=positiveAngle(sign*(theta-start));
    const double angle_eps=eps/std::max(radius,radial);
    if(2*M_PI-delta<=angle_eps) delta=0;
    if(delta>sweep+angle_eps) return best;
    delta=std::min(delta,sweep);
    RoadProjection q;q.fraction=delta/sweep;
    const double angle=start+sign*delta;
    q.point.x=cx+radius*std::cos(angle);q.point.y=cy+radius*std::sin(angle);
    q.point.z=a.z+q.fraction*(b.z-a.z);q.yaw=angle+sign*M_PI/2;
    accept(q,sign*(radius-radial));
    return best;
  }
  if(type!=1 && type!=2) return best;
  const std::size_t count = type == 1 ? samples.size : 2;
  const auto sample = [&](std::size_t i) {
    return type == 1 ? samples.read(samples.data, i) : (i == 0 ? a : b);
  };
  double total=0;for(std::size_t i=1;i<count;++i)total+=distance(sample(i-1),sample(i));
  if(!std::isfinite(total)||total<=0)return best;
  double offset=0;
  for(std::size_t i=1;i<count;++i) {
    const auto& u=sample(i-1);const auto& v=sample(i);
    const double len=distance(u,v);
    if(len==0)continue;
    const double dx=(v.x-u.x)/len,dy=(v.y-u.y)/len;
    double along=(p.x-u.x)*dx+(p.y-u.y)*dy;
    // Union of finite segment strips, with no invented round/miter joins.
    // Splitting a segment preserves this same road region.
    if(along>=-eps && along<=len+eps) {
      along=std::max(0.0,std::min(len,along));
      RoadProjection q;q.segment=i-1;q.segment_fraction=along/len;
      q.fraction=(offset+along)/total;q.yaw=std::atan2(dy,dx);
      q.point.x=u.x+along*dx;q.point.y=u.y+along*dy;
      q.point.z=u.z+q.segment_fraction*(v.z-u.z);
      accept(q,dx*(p.y-u.y)-dy*(p.x-u.x));
    }
    offset+=len;
  }
  return best;
}
int attachRoad(GeometryGraph& graph,std::size_t index,
               const RoadProjection& q,double snap) {
  const auto original=graph.edges.at(index);
  const auto& a=graph.nodes.at(original.start_node_id).point;
  const auto& b=graph.nodes.at(original.end_node_id).point;
  const double da=distance(a,q.point),db=distance(b,q.point);
  if(da<=snap || db<=snap) return da<=db?original.start_node_id:original.end_node_id;
  if(graph.nodes.size()>std::numeric_limits<uint16_t>::max())
    throw std::length_error("temporary node exceeds Edge uint16 index");
  const int node_index=graph.nodes.size();
  Node node;node.point=q.point;node.orientation=orientation(q.yaw);
  node.id="gp_split_"+std::to_string(node_index);
  auto first=original,second=original;
  first.end_node_id=node_index;second.start_node_id=node_index;
  first.end_id=node.id;second.start_id=node.id;
  if(original.type==1) {
    first.points.assign(original.points.begin(),original.points.begin()+q.segment+1);
    first.orientations.assign(original.orientations.begin(),original.orientations.begin()+q.segment+1);
    second.points.assign(original.points.begin()+q.segment+1,original.points.end());
    second.orientations.assign(original.orientations.begin()+q.segment+1,original.orientations.end());
    // Existing samples retain their heading; only the inserted sample needs interpolation.
    const auto& u=original.orientations[q.segment];const auto& v=original.orientations[q.segment+1];
    auto yaw=[](const Quaternion& r) {
      return std::atan2(2*(r.w*r.z+r.x*r.y),1-2*(r.y*r.y+r.z*r.z));
    };
    const double y0=yaw(u),dy=std::remainder(yaw(v)-y0,2*M_PI);
    const auto heading=orientation(y0+q.segment_fraction*dy);
    if(q.segment_fraction>0) {first.points.push_back(q.point);first.orientations.push_back(heading);}
    if(q.segment_fraction<1) {second.points.insert(second.points.begin(),q.point);second.orientations.insert(second.orientations.begin(),heading);}
  }
  if(original.weight<kBlockedWeight) {
    first.weight=original.weight*q.fraction;
    second.weight=original.weight-first.weight;
  } // otherwise BOTH retain the original blocked weight
  graph.nodes.push_back(node);graph.edges[index]=first;graph.edges.push_back(second);
  return node_index;
}
}
