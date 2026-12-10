/*********************************************************************
*
* Software License Agreement (BSD License)
*
*  Copyright (c) 2008, Willow Garage, Inc.
*  All rights reserved.
*
*  Redistribution and use in source and binary forms, with or without
*  modification, are permitted provided that the following conditions
*  are met:
*
*   * Redistributions of source code must retain the above copyright
*     notice, this list of conditions and the following disclaimer.
*   * Redistributions in binary form must reproduce the above
*     copyright notice, this list of conditions and the following
*     disclaimer in the documentation and/or other materials provided
*     with the distribution.
*   * Neither the name of the Willow Garage nor the names of its
*     contributors may be used to endorse or promote products derived
*     from this software without specific prior written permission.
*
*  THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
*  "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
*  LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
*  FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
*  COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
*  INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
*  BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
*  LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
*  CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
*  LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
*  ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
*  POSSIBILITY OF SUCH DAMAGE.
*
* Author: Eitan Marder-Eppstein
*********************************************************************/
#include <route_planner_core/planner.hpp>
#include <route_planner_core/road_geometry.hpp>
#include <route_planner_core/plan_validation.hpp>
#include <route_planner_core/direct_decoder.hpp>
#include <route_planner_core/tsp.hpp>
#include <geo_lib/geo_ulti.h>
#include <glog/logging.h>
#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdlib>
#include <ctime>
#include <limits>
#include <stdexcept>
#include <utility>

namespace gp_core {
using planning_fault::PlanErrorCode;
using planning_fault::PlanFault;
namespace {
// 与既有航向提取一致，包括未归一化四元数及两极附近的分支。
double yawFromQuat(const Quaternion& q) {
  const double xx = q.x*q.x, yy = q.y*q.y, zz = q.z*q.z, ww = q.w*q.w;
  const double s = -2 * (q.x*q.z - q.w*q.y) / (xx+yy+zz+ww);
  if (s <= -0.99999) return -2 * std::atan2(q.y, q.x);
  if (s >= 0.99999) return 2 * std::atan2(q.y, q.x);
  return std::atan2(2 * (q.x*q.y + q.w*q.z), ww + xx - yy - zz);
}

Quaternion quatFromYaw(double yaw) {
  Quaternion q;
  q.z = std::sin(yaw/2);
  q.w = std::cos(yaw/2);
  return q;
}
}  // namespace

Time Planner::routeStamp() const {
  const auto wall = std::chrono::system_clock::now().time_since_epoch();
  const auto seconds = std::chrono::duration_cast<std::chrono::seconds>(wall);
  Time stamp;
  stamp.sec = static_cast<std::int32_t>(seconds.count());
  stamp.nanosec = static_cast<std::uint32_t>(
      std::chrono::duration_cast<std::chrono::nanoseconds>(wall-seconds).count());
  return stamp;
}

void Planner::logCurrentFault() const {
  if (!current_fault_.ok()) { LOG(ERROR) << current_fault_.format(); }
}

void Planner::message(SourceLocation location, MessageLevel level, const char* format, ...) const {
  std::va_list args;
  va_start(args, format);
  writeMessage(location, level, format, args);
  va_end(args);
}

void Planner::remember(const GeometryGraph& graph, const std::vector<int>& indices) {
  // 重规划只读取这三个历史计数，搜索使用当次地图。
  history_size_ = {graph.nodes.size(), graph.edges.size(), indices.size()};
}

bool Planner::assembleResult(const GeometryGraph& graph, const std::vector<int>& indices, RoutePath& result) {
  RoutePath candidate;
  if (!reconfigurePlan(graph, indices, candidate)) return false;
  result = std::move(candidate);
  return true;
}

bool Planner::route(const RouteRequest& request, GeometryGraph graph, RouteResponse& result) {
  result = RouteResponse{};
  return checkRouteRequest(request) && routeOnMap(request, std::move(graph), result);
}

bool Planner::sortWaypoints(const TspRequest& request, GeometryGraph graph, TspResponse& result) {
  result = TspResponse{};
  current_fault_.clear();
  return sortOnMap(request, std::move(graph), result);
}

	bool Planner::dynamic_changemap(Pose p_start, Pose p_goal, GeometryGraph& route_map)
	{
		d_plan_update_start_ = false;
		d_plan_update_goal_ = false;
		Geolib::Point ps(p_start.position.x, p_start.position.y, yawFromQuat(p_start.orientation));
		Geolib::Point pe(p_goal.position.x, p_goal.position.y, yawFromQuat(p_goal.orientation));
		bool update_start = false, update_goal = false;
		Geolib::Point d_out, d_back;
		int d_out_index = -1, d_back_index = -1;

		for(int i=0;i<route_map.areas.size();i++)
        {
			if(update_goal)break;
            if(route_map.areas[i].type == 1 && route_map.areas[i].name == "d_plan")
            {
				std::vector<Geolib::Point> geo_area;
                for(int j=0;j<route_map.areas[i].points.size();j++)
                {
                    geo_area.push_back(Geolib::Point(route_map.areas[i].points[j].x, route_map.areas[i].points[j].y));
				}
				if(Geolib::isInPolygonClose(pe, geo_area))
				{
					for(int j=0;j<route_map.nodes.size();j++)
        			{
						if(route_map.nodes[j].name == "d_out")
						{
							Geolib::Point pt(route_map.nodes[j].point.x,route_map.nodes[j].point.y, yawFromQuat(p_goal.orientation));
							if(Geolib::isInPolygonClose(pt, geo_area))
							{
								LOG(INFO) << "dynamic_changemap update_goal";
								message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : dynamic_changemap update_goal, d_out %.2f %.2f",pt.x, pt.y);
								d_out = pt;
								d_out_index = j;
								update_goal = true;
								break;
							}
						}
					}
					for(int j=0;j<route_map.nodes.size();j++)
        			{
						if(route_map.nodes[j].name == "d_back")
						{
							Geolib::Point pt(route_map.nodes[j].point.x,route_map.nodes[j].point.y, yawFromQuat(p_start.orientation));
							if(Geolib::isInPolygonClose(pt, geo_area))
							{
								LOG(INFO) << "dynamic_changemap update_start";
								message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : dynamic_changemap update_start, d_back %.2f %.2f",pt.x, pt.y);
								d_back = pt;
								d_back_index = j;
								break;
							}
						}
					}
				}
            }
        }
		for(int i=0;i<route_map.areas.size();i++)
        {
			if(update_start)break;
            if(route_map.areas[i].type == 1 && route_map.areas[i].name == "d_plan")
            {
				std::vector<Geolib::Point> geo_area;
                for(int j=0;j<route_map.areas[i].points.size();j++)
                {
                    geo_area.push_back(Geolib::Point(route_map.areas[i].points[j].x, route_map.areas[i].points[j].y));
				}
				if(Geolib::isInPolygonClose(ps, geo_area))
				{
					for(int j=0;j<route_map.nodes.size();j++)
        			{
						if(route_map.nodes[j].name == "d_back")
						{
							Geolib::Point pt(route_map.nodes[j].point.x,route_map.nodes[j].point.y, yawFromQuat(p_start.orientation));
							if(Geolib::isInPolygonClose(pt, geo_area))
							{
								LOG(INFO) << "dynamic_changemap update_start";
								message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : dynamic_changemap update_start, d_back %.2f %.2f",pt.x, pt.y);
								d_back = pt;
								d_back_index = j;
								update_start = true;
								break;
							}
						}
					}
					for(int j=0;j<route_map.nodes.size();j++)
        			{
						if(route_map.nodes[j].name == "d_out")
						{
							Geolib::Point pt(route_map.nodes[j].point.x,route_map.nodes[j].point.y, yawFromQuat(p_goal.orientation));
							if(Geolib::isInPolygonClose(pt, geo_area))
							{
								LOG(INFO) << "dynamic_changemap update_goal";
								message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : dynamic_changemap update_goal, d_out %.2f %.2f",pt.x, pt.y);
								d_out = pt;
								d_out_index = j;
								break;
							}
						}
					}
				}
            }
        }
		LOG(INFO) << "dynamic update_start "<<update_start<<"  update_goal "<<update_goal;
		message(GP_SOURCE_LOCATION, MessageLevel::info, "dynamic update_start %d  update_goal %d",update_start,update_goal);
		if(d_back_index == -1 || d_out_index == -1)
		{
			LOG(INFO) << "no d_out or d_back point , stop update ";
			return true;
		}
		else
		{
			double yaw = atan2(d_back.y - d_out.y, d_back.x - d_out.x);
			d_back.th = yaw;
			d_out.th = yaw;
		}
		if(!update_start && !update_goal)
		{
			return true;
		}
		bool goal_dir_reserve = false;
		if(update_goal)
		{
			for(int i=0;i<route_map.areas.size();i++)
			{
				if(route_map.areas[i].type == 1 && route_map.areas[i].name == "d_plan_re")
				{
					LOG(INFO) << "d_plan_re area ";
					std::vector<Geolib::Point> geo_area;
					for(int j=0;j<route_map.areas[i].points.size();j++)
					{
						geo_area.push_back(Geolib::Point(route_map.areas[i].points[j].x, route_map.areas[i].points[j].y));
					}
					if(Geolib::isInPolygonClose(pe, geo_area))
					{
						LOG(INFO) << "goal_dir_reserve ";
						goal_dir_reserve = true;
						break;
					}
				}
			}
		}
		Geolib::Point dispoint;
		Point gstart, gend;
		for(int j=0;j<route_map.nodes.size();j++)
        {
			if(fabs(route_map.nodes[j].point.x - pe.x) + fabs(route_map.nodes[j].point.y - pe.y) < 0.4)
			{
				LOG(INFO) << "end in point  "<<route_map.nodes[j].point.x<<"  "<<route_map.nodes[j].point.y;
				message(GP_SOURCE_LOCATION, MessageLevel::info, "end in point");
				update_goal = false;
				break;
			}
		}


		// 		// return true;
		// 		break;

		for(int j=0;j<route_map.nodes.size();j++)
        {
			if(fabs(route_map.nodes[j].point.x - ps.x) + fabs(route_map.nodes[j].point.y - ps.y) < 0.4)
			{
				LOG(INFO) << "start in point"<<route_map.nodes[j].point.x<<"  "<<route_map.nodes[j].point.y;
				message(GP_SOURCE_LOCATION, MessageLevel::info, "start in point");
				update_start = false;
				break;
			}
		}
		// 		// return true;
		// 		break;
		LOG(INFO) << "dynamic2 update_start "<<update_start<<"  update_goal "<<update_goal;
		message(GP_SOURCE_LOCATION, MessageLevel::info, "dynamic2 update_start %d  update_goal %d",update_start,update_goal);
		if(update_start && update_goal)
		{
			LOG(INFO) << "update both start and goal. will stop update ";
			return true;
		}
		if(update_goal)//d_out ->  pe
		{
			d_plan_update_start_ = false;
			d_plan_update_goal_ = true;
			//生成bezier路线
			Geolib::Point p_mid = pe;

			double tmp_dis = d_out.distance(p_mid);
			Geolib::Point pb1 = d_out.paralPoint(tmp_dis*dynamic_bezier_factor_);
			Geolib::Point pb2 = p_mid.paralPoint(-tmp_dis*dynamic_bezier_factor_);
			if(goal_dir_reserve)
				pb2 = p_mid.paralPoint(tmp_dis*dynamic_bezier_factor_);
			std::vector<Geolib::Point> control_points;
			control_points.push_back(d_out);
			control_points.push_back(pb1);
			control_points.push_back(pb2);
			control_points.push_back(p_mid);
			Geolib::GeoBezier bes1(control_points);
			std::vector<Geolib::Point> pss = bes1.innerCom(0.05);
			// 	pss.push_back(pss2[i]);

			//添加路网
			Node node_tmp;
	        node_tmp.point.x = pe.x;
			node_tmp.point.y = pe.y;

			double yaw = pe.th;
			node_tmp.orientation = quatFromYaw(yaw);
			if(goal_dir_reserve)
			node_tmp.orientation = quatFromYaw(yaw + M_PI);
			node_tmp.limit.id=0;
			node_tmp.limit.task_id=0;
			node_tmp.limit.direct_fix=false;
			node_tmp.limit.name="";
            node_tmp.limit.startdelay=0;
			node_tmp.limit.enddelay=0;
 			route_map.nodes.push_back(node_tmp);//加一个点
			Edge edgetmp = route_map.edges[0];
			edgetmp.type = 1;
			edgetmp.points.clear();
			edgetmp.orientations.clear();
			edgetmp.weight = int(pss.size())*0.05;
			edgetmp.limit.direct = 110;
			edgetmp.limit.maxspeed=d_plan_speed_;
			for(int i=0;i<pss.size();i++)
			{
				Point pt;
				pt.x = pss[i].x;
				pt.y = pss[i].y;
				pt.z = 0.0;
				edgetmp.points.push_back(pt);
				edgetmp.orientations.push_back(quatFromYaw(pss[i].th));
			}
			message(GP_SOURCE_LOCATION, MessageLevel::info, "add %zu points",pss.size());
			route_map.edges.push_back(edgetmp);//加边

			route_map.edges[route_map.edges.size()-1].start_node_id = d_out_index;
			route_map.edges[route_map.edges.size()-1].end_node_id = route_map.nodes.size()-1;
			return true;
		}

		if(update_start)//ps ->  d_back
		{
			d_plan_update_start_ = true;
			d_plan_update_goal_ = false;
			//生成bezier路线m
			double tmp_dis = ps.distance(d_back);
			Geolib::Point pb1 = ps.paralPoint(tmp_dis*dynamic_bezier_factor_);
			Geolib::Point pb2 = d_back.paralPoint(-tmp_dis*dynamic_bezier_factor_);

			std::vector<Geolib::Point> control_points;
			control_points.push_back(ps);
			control_points.push_back(pb1);
			control_points.push_back(pb2);
			control_points.push_back(d_back);
			Geolib::GeoBezier bes(control_points);
			std::vector<Geolib::Point> pss = bes.innerCom(0.05);

			//添加路网
			Node node_tmp;
	        node_tmp.point.x = ps.x;
			node_tmp.point.y = ps.y;

			double yaw = ps.th;
			node_tmp.orientation = quatFromYaw(yaw);;
			node_tmp.limit.id=0;
			node_tmp.limit.task_id=0;
			node_tmp.limit.direct_fix=false;
			node_tmp.limit.name="";
            node_tmp.limit.startdelay=0;
			node_tmp.limit.enddelay=0;
 			route_map.nodes.push_back(node_tmp);//加一个点
			Edge edgetmp = route_map.edges[0];
			edgetmp.type = 1;
			edgetmp.points.clear();
			edgetmp.orientations.clear();
			edgetmp.weight = int(pss.size())*0.05;
			edgetmp.limit.direct = 110;
			edgetmp.limit.maxspeed=d_plan_speed_;
			for(int i=0;i<pss.size();i++)
			{
				Point pt;
				pt.x = pss[i].x;
				pt.y = pss[i].y;
				pt.z = 0.0;
				edgetmp.points.push_back(pt);
				edgetmp.orientations.push_back(quatFromYaw(pss[i].th));
			}

			route_map.edges.push_back(edgetmp);//加边

			route_map.edges[route_map.edges.size()-1].start_node_id = route_map.nodes.size()-1;
			route_map.edges[route_map.edges.size()-1].end_node_id = d_back_index;
			return true;
		}
		return true;
	}
bool Planner::checkRouteRequest(const RouteRequest& req) {
        current_fault_.clear();
        if (!isFiniteRoutePose(req.start)) {
            current_fault_.trySet(PlanErrorCode::GP2001_INVALID_START_POSE, "route_request");
            current_fault_.put("x", req.start.position.x);
            current_fault_.put("y", req.start.position.y);
            current_fault_.put("plan_type", req.plantype);
            logCurrentFault();
            return false;
        }
        if (!isFiniteRoutePose(req.goal)) {
            current_fault_.trySet(PlanErrorCode::GP2002_INVALID_GOAL_POSE, "route_request");
            current_fault_.put("x", req.goal.position.x);
            current_fault_.put("y", req.goal.position.y);
            current_fault_.put("plan_type", req.plantype);
            logCurrentFault();
            return false;
        }
        for (size_t i = 0; req.plantype == 40 && i < req.points.size(); ++i) {
            if (!isFiniteRoutePose(req.points[i])) {
                current_fault_.trySet(PlanErrorCode::GP2003_INVALID_WAYPOINT_POSE, "route_request");
                current_fault_.put("waypoint_index", i);
                current_fault_.put("waypoint_count", req.points.size());
                logCurrentFault();
                return false;
            }
        }
    return true;
}
bool Planner::routeOnMap(const RouteRequest& req, GeometryGraph route_map, RouteResponse& res) {
		const size_t filtered_boundary_count = filterBoundaryEdges(route_map);
		LOG(INFO) << "filtered " << filtered_boundary_count
				  << " boundary edges, " << route_map.edges.size()
				  << " planning edges remain";
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : filtered %zu boundary edges, %zu planning edges remain",
					filtered_boundary_count, route_map.edges.size());
        const PlanFault route_map_failure =
            validateRouteMap(route_map, "route_map_input");
        if (!route_map_failure.ok()) {
            current_fault_.adopt(route_map_failure);
            logCurrentFault();
            return false;
        }


		for (int i = 0; i < (int)route_map.edges.size(); i++) {
		LOG(INFO) << "edge id: " << route_map.edges[i].id
					<< ", start_id: " << route_map.edges[i].start_id
					<< ", end_id: " << route_map.edges[i].end_id
					<< ", weight: " << route_map.edges[i].weight
					<< ", type: " << route_map.edges[i].type
					<< ", start_node_id: " << route_map.edges[i].start_node_id
					<< ", end_node_id: " << route_map.edges[i].end_node_id;
		}
		std::vector<int> plan_index;
		std::vector<int> plan_index1;
		std::vector<int> plan_index2;
		Pose mid_goal;
		std::vector<Pose> unstop_points = req.points;
		Edge tmp_edge1, tmp_edge2;
		if(getRoutePlan(req.start, req.goal, route_map, plan_index,unstop_points,req.plantype))
		{
			if(plan_index.size() > 2)
			{
				//检查规则是否满足
				bool check_ok = true;
				for(int i=0;i<replanRulers_.size();i++)
				{
					LOG(INFO)<< "check ruler "<<i<<" "<<replanRulers_[i].first_id<<"  "<<replanRulers_[i].second_id<<"  "<<replanRulers_[i].add_id;
					message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : ruler %d  %s  %s  %s",i,replanRulers_[i].first_id.c_str(),
					replanRulers_[i].second_id.c_str(),replanRulers_[i].add_id.c_str());
					for(int j = 1;j<plan_index.size() - 1;j++)
					{
						if(!getEdge(route_map, tmp_edge1, plan_index[j-1], plan_index[j]))
						{
							current_fault_.trySet(PlanErrorCode::GP7001_RULE_PATH_EDGE_MISSING,
							               "replan_rule_check");
							current_fault_.put("rule_index", i);
							current_fault_.put("path_position", j - 1);
							current_fault_.put("from_id", route_map.nodes[plan_index[j-1]].id);
							current_fault_.put("to_id", route_map.nodes[plan_index[j]].id);
							logCurrentFault();
							LOG(INFO) << "getEdge failed";
							message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : getEdge failed");
							return false;
						}
						if(!getEdge(route_map, tmp_edge2, plan_index[j], plan_index[j+1]))
						{
							current_fault_.trySet(PlanErrorCode::GP7001_RULE_PATH_EDGE_MISSING,
							               "replan_rule_check");
							current_fault_.put("rule_index", i);
							current_fault_.put("path_position", j);
							current_fault_.put("from_id", route_map.nodes[plan_index[j]].id);
							current_fault_.put("to_id", route_map.nodes[plan_index[j+1]].id);
							logCurrentFault();
							LOG(INFO) << "getEdge failed";
							message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : getEdge failed");
							return false;
						}
						message(GP_SOURCE_LOCATION, MessageLevel::error, "^^^^  %d  %s  %s",j,tmp_edge1.id.c_str(),tmp_edge2.id.c_str());
						if(tmp_edge1.id == replanRulers_[i].first_id && tmp_edge2.id == replanRulers_[i].second_id)
						{
							bool got_point = false;
							for(int k=0;k<route_map.nodes.size();k++)
							{
								if(route_map.nodes[k].id == replanRulers_[i].add_id)
								{
									mid_goal.position = route_map.nodes[k].point;
									mid_goal.orientation = route_map.nodes[k].orientation;
									got_point = true;
									break;
								}
							}
							if(!got_point) {
								current_fault_.trySet(PlanErrorCode::GP7002_RULE_ADD_NODE_MISSING,
								               "replan_rule_check");
								current_fault_.put("rule_index", i);
								current_fault_.put("add_node_id", replanRulers_[i].add_id);
								current_fault_.put("node_count", route_map.nodes.size());
								logCurrentFault();
								return false;
							}
							LOG(INFO) << "ruler checked, add point: "<<mid_goal.position.x<<" "<<mid_goal.position.y;
							message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : ruler checked, add point: %.2f %.2f",mid_goal.position.x,mid_goal.position.y);
							check_ok = false;
							break;
						}
					}
					if(!check_ok)
						break;
				}
				if(!check_ok)
				{
					unstop_points.clear();
					unstop_points.push_back(req.start);
					unstop_points.push_back(mid_goal);
					unstop_points.push_back(req.goal);
					if(!unStopPlan(route_map,unstop_points,plan_index,yawFromQuat(req.start.orientation)))
					{
						current_fault_.put("trigger_rule_type", "replan_rule");
						logCurrentFault();
						return false;
					}
					if(plan_index.empty())
					{
						current_fault_.trySet(PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE,
						               "replan_rule_result");
						logCurrentFault();
						LOG(INFO) << "empty plan";
						message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>empty plan");
						return false;
					}
				}

			}
			if(plan_index.size() > 2)
			{
				//检查规则是否满足
				bool check_ok = true;
				for(int i=0;i<pathRulers_.size();i++)
				{
					LOG(INFO)<< "check ruler "<<i<<" "<<pathRulers_[i].goal_id<<"  "<<pathRulers_[i].check_id<<"  "<<pathRulers_[i].add_id;
					message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : ruler %d  %s  %s  %s",i,pathRulers_[i].goal_id.c_str(),
					pathRulers_[i].check_id.c_str(),pathRulers_[i].add_id.c_str());
					std::string c_goal_id = route_map.nodes[plan_index[plan_index.size() - 1]].id;
					if(c_goal_id != pathRulers_[i].goal_id)
						continue;
					for(int j = 0;j<plan_index.size() - 1;j++)
					{
						std::string check_id = route_map.nodes[plan_index[j]].id;
						message(GP_SOURCE_LOCATION, MessageLevel::error, "%d  %s",j,check_id.c_str());
						if(check_id == pathRulers_[i].check_id)
						{
							bool got_point = false;
							for(int k=0;k<route_map.nodes.size();k++)
							{
								message(GP_SOURCE_LOCATION, MessageLevel::error, "    %d  [%s]  [%s]",k,route_map.nodes[k].id.c_str(),pathRulers_[i].add_id.c_str());
								if(route_map.nodes[k].id == pathRulers_[i].add_id)
								{
									mid_goal.position = route_map.nodes[k].point;
									mid_goal.orientation = route_map.nodes[k].orientation;
									got_point = true;
									break;
								}
							}
							if(got_point)
							{
								LOG(INFO) << "pathruler checked, add point: "<<mid_goal.position.x<<" "<<mid_goal.position.y;
								message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : pathruler checked, add point: %.2f %.2f",mid_goal.position.x,mid_goal.position.y);
								check_ok = false;
								break;
							}
							else
							{
								current_fault_.trySet(PlanErrorCode::GP7002_RULE_ADD_NODE_MISSING,
								               "path_rule_check");
								current_fault_.put("rule_index", i);
								current_fault_.put("add_node_id", pathRulers_[i].add_id);
								current_fault_.put("node_count", route_map.nodes.size());
								logCurrentFault();
								LOG(INFO) << "pathruler checked , can not got add point : "<<pathRulers_[i].add_id;
								message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : pathruler checked , can not got add point : %s",pathRulers_[i].add_id.c_str());
								return false;
							}
						}

					}
					if(!check_ok)
						break;
				}
				if(!check_ok)
				{
					unstop_points.clear();
					unstop_points.push_back(req.start);
					unstop_points.push_back(mid_goal);
					unstop_points.push_back(req.goal);
					if(!unStopPlan(route_map,unstop_points,plan_index,yawFromQuat(req.start.orientation)))
					{
						current_fault_.put("trigger_rule_type", "path_rule");
						logCurrentFault();
						return false;
					}
					if(plan_index.empty())
					{
						current_fault_.trySet(PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE,
						               "path_rule_result");
						logCurrentFault();
						LOG(INFO) << "empty plan";
						message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>empty plan");
						return false;
					}
				}

			}
		}
		else
		{
            if (current_fault_.ok()) {
                current_fault_.trySet(PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE, "get_route_plan");
            }
            logCurrentFault();
			return false;
		}
		if(plan_index.size() == 2 && plan_index[0] == plan_index[1])
		{
			res.routepath.header.frame_id = "same_mode";
			LOG(INFO) << "end planning, local mode";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : plan over local mode");
			return true;
		}
        if (!assembleResult(route_map, plan_index, res.routepath)) {
            if (current_fault_.ok()) {
                current_fault_.trySet(PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE, "reconfigure_plan");
            }
            logCurrentFault();
            return false;
        }
		LOG(INFO) << "end planning";
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : plan over");
		return true;
	}
	bool Planner::getRoutePlan(Pose start,Pose goal, GeometryGraph& route_map,
			std::vector<int> &routepath_index, const std::vector<Pose>& unstop_points, int plan_type)
	{
		routepath_index.clear();
		selected_segments_.clear();
        if (!isFiniteRoutePose(start)) {
            current_fault_.trySet(PlanErrorCode::GP2001_INVALID_START_POSE, "get_route_plan");
            return false;
        }
        if (!isFiniteRoutePose(goal)) {
            current_fault_.trySet(PlanErrorCode::GP2002_INVALID_GOAL_POSE, "get_route_plan");
            return false;
        }
        if (plan_type != 10 && plan_type != 11 && plan_type != 12 && plan_type != 40) {
            current_fault_.trySet(PlanErrorCode::GP2004_UNSUPPORTED_PLAN_TYPE, "get_route_plan");
            current_fault_.put("plan_type", plan_type);
            current_fault_.put("supported", "10,11,12,40");
            return false;
        }
        if (chassistype_ != 10 && chassistype_ != 20) {
            current_fault_.trySet(PlanErrorCode::GP2005_UNSUPPORTED_CHASSIS_TYPE, "planner_config");
            current_fault_.put("chassis_type", chassistype_);
            return false;
        }
        if (!std::isfinite(turn_angle_threshold_) || turn_angle_threshold_ < 0.0 ||
            turn_angle_threshold_ > M_PI) {
            current_fault_.trySet(PlanErrorCode::GP2006_INVALID_TURN_THRESHOLD, "planner_config");
            current_fault_.put("turn_angle_threshold_rad", turn_angle_threshold_);
            return false;
        }
        if (!std::isfinite(planner_yaw_) || planner_yaw_ < 0.0 || planner_yaw_ > M_PI) {
            current_fault_.trySet(PlanErrorCode::GP2007_INVALID_START_YAW_THRESHOLD, "planner_config");
            current_fault_.put("start_yaw_threshold_rad", planner_yaw_);
            return false;
        }
        const PlanFault map_failure =
            validateRouteMap(route_map, "get_route_plan_input");
        if (!map_failure.ok()) {
            current_fault_.adopt(map_failure);
            return false;
        }

        LOG(INFO) << "GP_MAP_SNAPSHOT plan_type=" << plan_type
                  << " source=current_request nodes=" << route_map.nodes.size()
                  << " edges=" << route_map.edges.size()
                  << " frame=" << route_map.header.frame_id
                  << " stamp=" << route_map.header.stamp.sec << "." << route_map.header.stamp.nanosec;
		Pose p_start, p_goal;
		p_start = start;
		p_goal = goal;
		if(!dynamic_changemap(p_start, p_goal, route_map)) {
			current_fault_.trySet(PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE,
			               "dynamic_changemap");
			return false;
		}
		const PlanFault changed_map_failure =
			validateRouteMap(route_map, "after_dynamic_changemap");
		if(!changed_map_failure.ok()) {
			current_fault_.adopt(changed_map_failure);
			return false;
		}
		robot_yaw_ = yawFromQuat(p_start.orientation);
		if(plan_type == 10)//new plan
		{
			LOG(INFO) << "new plan";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>new plan");
		}
		else if (plan_type == 11)//replan  主要操作为去除当前要走的那条边
		{
            const HistorySize history = historySize();
            if (history.nodes == 0 || history.edges == 0 || history.indices == 0) {
                current_fault_.trySet(PlanErrorCode::GP2010_REPLAN_WITHOUT_HISTORY, "replan_prepare");
                current_fault_.put("old_node_count", history.nodes);
                current_fault_.put("old_edge_count", history.edges);
                current_fault_.put("old_path_size", history.indices);
                return false;
            }
			LOG(INFO) << "replan";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>replan");
			replan_flag_ = true;
			LOG(INFO) << "sleep wait for obs update";
            if (!prepareObstaclePoints()) {
                if (current_fault_.ok()) {
                    current_fault_.trySet(PlanErrorCode::GP7003_POINTCLOUD_PROCESS_FAILED,
                                   "replan_pointcloud");
                }
                return false;
            }

		}
		else if (plan_type == 12)//traffic plan 起点固定，终点为随机点
		{
			LOG(INFO) << "traffic plan";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>traffic plan");
			std::vector<Point> park_points;
			for(int i=0;i<route_map.nodes.size();i++)
			{
				if(route_map.nodes[i].name == "park")
				{
					park_points.push_back(route_map.nodes[i].point);
				}
			}
			if(park_points.empty())
			{
                current_fault_.trySet(PlanErrorCode::GP2009_NO_PARK_NODE, "traffic_plan");
                current_fault_.put("node_count", route_map.nodes.size());
				return false;
			}
			srand((unsigned)time(NULL));
			int swap1 = (int)(rand()%(int(park_points.size())) );
			p_goal.position = park_points[swap1];
			//此处调用是直接执行，可能会出现起点和终点相同导致轨迹为空的情况
			if(fabs(p_goal.position.x - p_start.position.x) < 0.1 && fabs(p_goal.position.y - p_start.position.y) < 0.1)
			{
				if(swap1 == park_points.size()-1) swap1 = -1;
				p_goal.position = park_points[swap1 + 1];
			}
		}
		else if (plan_type == 40)//unstop plan
		{
			LOG(INFO) << "unstop plan  "<<int(unstop_points.size())<<" points";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>unstop plan");
						std::vector<int> localpathpoint;
			if(!unStopPlan(route_map,unstop_points,localpathpoint,robot_yaw_))
			{
                return false;
			}
			if(localpathpoint.empty())
			{
				LOG(INFO) << "empty plan";
				message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>empty plan");
				return false;
			}
			remember(route_map, localpathpoint);
			routepath_index = localpathpoint;
			replan_flag_ = false;
			return true;
		}
		else
		{
			LOG(INFO) << "wrong plan type";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>wrong plan type : %d",plan_type);
			return false;
		}
		int start_node = -1, goal_node = -1;
		if(!updateGraph(route_map, p_start, start_node, true,
                        PlanErrorCode::GP4001_START_OFF_GRAPH))
		{
			LOG(INFO) << "updateGraph failed  start_node: "<<start_node;
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>updateGraph failed  start_node: %d ",start_node);
			return false;
		}
		LOG(INFO) << "start_node: "<<start_node;
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : start_node: %d ",start_node);
		if(!updateGraph(route_map,p_goal,goal_node))
		{
			LOG(INFO) << "updateGraph failed  goal_node "<<goal_node;
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>updateGraph failed goal_node %d",goal_node);
			return false;
		}
        // Both endpoints are attached before closing this request's working segments.
        if (plan_type == 11 && !updatepointcloudobstacle(route_map, {}, p_start)) return false;
		LOG(INFO) << "goal_node "<<goal_node;
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : goal_node %d",goal_node);
		if(start_node == goal_node)
		{
			LOG(INFO) << "start and goal is same ";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : start and goal is same ");
			routepath_index.push_back(start_node);
			routepath_index.push_back(start_node);
			return true;
		}
		Dijkstra djiplanner(route_map, search_log_);
		djiplanner.chassistype_ = chassistype_;
		djiplanner.setTurnAngleThreshold(turn_angle_threshold_);
		std::vector<int> pathpoint;
		if(chassistype_ == 10)//差分底盘，不需要考虑方向
		{
			RouteSearchResult search =
				djiplanner.findShortestPathResult(start_node, goal_node);
			if(!search.ok()) {
				current_fault_.adopt(search.failure, "normal_route_search");
				return false;
			}
			pathpoint = search.path;
		}
		else if(chassistype_ == 20)//阿克曼底盘：单次带航向状态搜索
		{
			const double robot_yaw = yawFromQuat(p_start.orientation);
			AckermannSearchResult search =
				djiplanner.findAckermannPathResult(
					start_node, goal_node, robot_yaw, planner_yaw_);
			if(!search.ok()) {
				current_fault_.adopt(search.failure, "ackermann_route_search");
				return false;
			}
			pathpoint = search.path;
			selected_segments_ = search.segments;
		}

		if(pathpoint.empty())
		{
			LOG(INFO) << "empty plan";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>empty plan");
			return false;
		}
		remember(route_map, pathpoint);
		routepath_index = pathpoint;

		replan_flag_ = false;

		return true;

	}
	bool Planner::unStopPlan(GeometryGraph& route_map, const std::vector<Pose>& unstop_points,
			std::vector<int> &routepath_index, double robot_yaw)
	{
        routepath_index.clear();
        selected_segments_.clear();
        for (size_t i = 0; i < unstop_points.size(); ++i) {
            if (!isFiniteRoutePose(unstop_points[i])) {
                current_fault_.trySet(PlanErrorCode::GP2003_INVALID_WAYPOINT_POSE, "unstop_prepare");
                current_fault_.put("waypoint_index", i);
                current_fault_.put("waypoint_count", unstop_points.size());
                return false;
            }
        }
        if (unstop_points.size() < 2) {
            current_fault_.trySet(PlanErrorCode::GP2008_TOO_FEW_WAYPOINTS, "unstop_prepare");
            current_fault_.put("waypoint_count", unstop_points.size());
            current_fault_.put("minimum_count", 2);
            return false;
        }

		LOG(INFO) << "start update map";
		std::vector<int> point_index;
		point_index.resize(unstop_points.size());
		if(!updateGraph(route_map, unstop_points[0], point_index[0], true,
                        PlanErrorCode::GP4001_START_OFF_GRAPH))
		{
			LOG(INFO) << "updateGraph failed  start_node "<<point_index[0];
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>updateGraph failed start_node %d",point_index[0]);
			return false;
		}
		for(int i=1;i<unstop_points.size();i++)
		{
			if(!updateGraph(route_map, unstop_points[i], point_index[i], false,
                            PlanErrorCode::GP4003_WAYPOINT_OFF_GRAPH))
			{
				LOG(INFO) << "updateGraph failed  node# "<<i<<" ("<<unstop_points[i].position.x<< ", "<<unstop_points[i].position.y<<")";
				message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>updateGraph failed node# %d (%.2f %.2f)",i,unstop_points[i].position.x,unstop_points[i].position.y);
				return false;
			}
		}
		LOG(INFO) << "update map over";
		Dijkstra djiplanner(route_map, search_log_);
		djiplanner.chassistype_ = chassistype_;
		djiplanner.setTurnAngleThreshold(turn_angle_threshold_);
		std::vector<int> pathpoint;
		if(chassistype_ == 10)//差分底盘，不需要考虑方向
		{
			for(int i=1;i<unstop_points.size();i++)
			{
				RouteSearchResult segment_search =
					djiplanner.findShortestPathResult(point_index[i-1], point_index[i]);
				if(!segment_search.ok()) {
					current_fault_.adopt(segment_search.failure, "unstop_segment");
					current_fault_.put("segment_index", i - 1);
					current_fault_.put("segment_from_waypoint", i - 1);
					current_fault_.put("segment_to_waypoint", i);
					return false;
				}
				std::vector<int> tmp_path = segment_search.path;
				int start_tmp_index = 1;
				if(i==1)start_tmp_index = 0;
				for(int j=start_tmp_index;j<tmp_path.size();j++)
				{
					pathpoint.push_back(tmp_path[j]);
				}
			}
		}
		else if(chassistype_ == 20)//阿克曼第一段使用单次状态搜索
		{
			AckermannSearchResult first_search =
				djiplanner.findAckermannPathResult(
					point_index[0], point_index[1], robot_yaw, planner_yaw_);
			if(!first_search.ok()) {
				current_fault_.adopt(first_search.failure, "unstop_first_segment");
				current_fault_.put("segment_index", 0);
				return false;
			}
			pathpoint = first_search.path;
			selected_segments_ = first_search.segments;

			// Preserve the existing business rule: later unstop segments use
			// the normal shortest-path search. Placeholder selections keep the
			// segment arrays aligned and let reconfigurePlan use legacy direct.
			for(int i=2;i<unstop_points.size();i++)
			{
				RouteSearchResult segment_search =
					djiplanner.findShortestPathResult(point_index[i-1], point_index[i]);
				if(!segment_search.ok()) {
					current_fault_.adopt(segment_search.failure, "unstop_segment");
					current_fault_.put("segment_index", i - 1);
					current_fault_.put("segment_from_waypoint", i - 1);
					current_fault_.put("segment_to_waypoint", i);
					return false;
				}
				const std::vector<int>& tmp_path = segment_search.path;
				for(size_t j=1;j<tmp_path.size();j++)
				{
					pathpoint.push_back(tmp_path[j]);
					PathSegmentSelection placeholder;
					placeholder.from = tmp_path[j - 1];
					placeholder.to = tmp_path[j];
					Edge legacy_edge;
					if(!getEdge(route_map, legacy_edge, placeholder.from, placeholder.to)) {
						current_fault_.trySet(PlanErrorCode::GP8003_PATH_EDGE_MISSING,
						                      "unstop_segment_materialize");
						current_fault_.put("from_index", placeholder.from);
						current_fault_.put("to_index", placeholder.to);
						return false;
					}
					placeholder.drive_direct = legacy_edge.limit.direct == 2 ? 2 : 3;
					selected_segments_.push_back(placeholder);
				}
			}
		}
		if(pathpoint.empty())
		{
			current_fault_.trySet(PlanErrorCode::GP8999_UNCLASSIFIED_FAILURE,
			               "unstop_result");
			LOG(INFO) << "empty plan";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>empty plan");
			return false;
		}
		routepath_index = pathpoint;
		return true;
	}
bool Planner::sortOnMap(const TspRequest& req, GeometryGraph route_map, TspResponse& res) {
		const size_t filtered_boundary_count = filterBoundaryEdges(route_map);
		LOG(INFO) << "filtered " << filtered_boundary_count
				  << " boundary edges for TSP, " << route_map.edges.size()
				  << " planning edges remain";
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : filtered %zu boundary edges for TSP, %zu planning edges remain",
					filtered_boundary_count, route_map.edges.size());

		//筛选禁行区域内的点
		LOG(INFO) << "request point size "<<int(req.points.size());
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : request point size  %d",int(req.points.size()));

		std::vector<Pose> tsp_plan_points;
		std::vector< std::vector<Geolib::Point> > areas;
		for (int i = 0; i < route_map.areas.size(); i++)
		{
			if(route_map.areas[i].name == "2" || route_map.areas[i].type == 2)//禁行区域
			{
				std::vector<Geolib::Point> areatmp;
				for (int j = 0; j < route_map.areas[i].points.size(); j++)
				{
					areatmp.push_back(Geolib::Point(route_map.areas[i].points[j].x, route_map.areas[i].points[j].y));
				}
				areas.push_back(areatmp);
			}
		}
		LOG(INFO) << "got "<<int(areas.size())<<" areas";
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : got %d areas",int(areas.size()));
		for(int i = 0;i < req.points.size(); i++)
		{
			Geolib::Point pt(req.points[i].position.x, req.points[i].position.y);
			bool point_ok = true;
			for(auto area : areas)
			{
				if(Geolib::isInPolygonClose(pt, area))
				{
					LOG(INFO) << "point ("<<pt.x<<" , "<<pt.y<<") in forbind area";
					message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : point (%.2f %.2f) in forbind area",pt.x,pt.y);
					point_ok = false;
					break;
				}
			}
			if(point_ok)
			{
				tsp_plan_points.push_back(req.points[i]);
			}
		}
		LOG(INFO) << "plan point size "<<int(tsp_plan_points.size());
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : plan point size  %d",int(tsp_plan_points.size()));

		if(tsp_plan_points.size() < 2)
		{
			current_fault_.trySet(PlanErrorCode::GP2008_TOO_FEW_WAYPOINTS, "tsp_points");
            current_fault_.put("effective_point_count", tsp_plan_points.size());
			LOG(INFO) << "not enough tsp points , only "<<int(tsp_plan_points.size())<<" points";
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>not enough tsp points , only %d points",int(tsp_plan_points.size()));
			return false;
		}
		int tmp_node;
		std::vector<int> oripath, tsppath;
		for(int i = 0;i < tsp_plan_points.size(); i++)
		{
			if(!updateGraph(route_map,tsp_plan_points[i], tmp_node))
			{
				LOG(INFO) << "can not find tsppoint #"<<i<<" ("<<tsp_plan_points[i].position.x<<" , "<<tsp_plan_points[i].position.y<<")";
				message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>can not find tsppoint #%d (%.2f %.2f)",i,tsp_plan_points[i].position.x,tsp_plan_points[i].position.y);
				return false;
			}
			oripath.push_back(tmp_node);
		}
		tsp tspplanner(route_map, search_log_);
		tsppath = tspplanner.findShortestPath(oripath, 1, 0);

		////根据轨迹构造返回变量，因为第一个点是机器人位置，所以规划点从数组第二位置开始记录

		for(int i = 1; i < tspplanner.allpath_.size();i++)
		{
			if(tspplanner.pathid_[i] > 0)
			{
				Pose pt;
				pt.position.x = route_map.nodes[tspplanner.allpath_[i]].point.x ;
				pt.position.y =  route_map.nodes[tspplanner.allpath_[i]].point.y;
				res.tsppath.push_back(pt);
				res.id.push_back(req.id[tspplanner.pathid_[i]]);//此处因为原始tsp申请数组不同，故和原版的下标计算相差一
				res.allpath.push_back(pt);
			}
		}
		LOG(INFO) << "tsp plan over . tsp points: "<<int(res.tsppath.size())<<" all points: "<<int(res.allpath.size());
        message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>tsp plan over . tsp points: %d all points: %d ",int(res.tsppath.size()),int(res.allpath.size()));
		return true;
	}
	bool Planner::getEdge(const GeometryGraph& route_map,
	                           Edge& edge, int start, int end,
	                           int preferred_edge_index)
	{
		if(preferred_edge_index < -1 ||
		   preferred_edge_index >= static_cast<int>(route_map.edges.size())) {
			return false;
		}
		bool flag = false;
		Edge tmp_edge;

		for(int i=0;i<route_map.edges.size();i++)
		{
			if(preferred_edge_index >= 0 && i != preferred_edge_index) continue;
			if(route_map.edges[i].start_node_id == start && route_map.edges[i].end_node_id == end)//从起点到终点
			{
				LOG(INFO) << "1-edge, start: " << start << ", end: " << end;
				LOG(INFO) << "1-edge, start_node_id:" << route_map.edges[i].start_node_id << ", end_node_id:" << 	route_map.edges[i].end_node_id;
				edge = route_map.edges[i];//将路网中存储的边的限制，放入edge中，供路径使用
				if(edge.limit.direct > 99)//全向表示的方向值
				{
                    DecodedDirect decoded;
                    if(!decodeDirect(edge.limit.direct, decoded)) {
                        message(GP_SOURCE_LOCATION, MessageLevel::warn, "[route_planner] getEdge invalid direct: %d", edge.limit.direct);
                        continue;
					}
                    if(decoded.a_to_b == 0) {
                        continue;
					}
                    edge.limit.direct = decoded.a_to_b;
				}
				else//老方向值
				{
					if(route_map.nodes[end].limit.task_id==22)//行车方向不变，通过目标点的task_id来判断是不是倒车入库那种
					{//ROS_INFO("[route_planner] : 1edge.limit.direct = 2;");
						edge.limit.direct = 2;
						//edge.limit.maxspeed = 0.5;
						//edge.limit.minspeed = -0.5;
					}
				}


				return true;
			}

			if(route_map.edges[i].start_node_id == end && route_map.edges[i].end_node_id == start)//起点和终点调换，对应的左右车道线数目也互换
			{
				edge = route_map.edges[i];
				edge.limit.left_lanenum = edge.limit.left_lanenum + edge.limit.right_lanenum;
				edge.limit.right_lanenum = edge.limit.left_lanenum - edge.limit.right_lanenum;
				edge.limit.left_lanenum = edge.limit.left_lanenum - edge.limit.right_lanenum;
				if(edge.type == 1)//预录点轨迹反转//速度，曲率等信息在move_base中统一处理，这里只关心位置和姿态
				{
					edge.points.clear();
					edge.orientations.clear();
					int num = route_map.edges[i].points.size();
					for(int j=0;j< num;j++)
					{
						edge.points.push_back(route_map.edges[i].points[num - j - 1]);
						edge.orientations.push_back(quatFromYaw(yawFromQuat(route_map.edges[i].orientations[num - j - 1]) + M_PI));
					}
				}
				if(edge.params.size() == 3)//弧线反向
				{
					edge.params[2] *= -1;
				}
			  	if(edge.limit.direct > 99)//全向表示的方向值
				{
                    DecodedDirect decoded;
                    if(!decodeDirect(edge.limit.direct, decoded)) {
                        message(GP_SOURCE_LOCATION, MessageLevel::warn, "[route_planner] getEdge invalid direct: %d", edge.limit.direct);
                        continue;
					}
                    if(decoded.b_to_a == 0) {
                        continue;
					}
                    edge.limit.direct = decoded.b_to_a;
				}
				else//老方向值
				{
					if(route_map.nodes[end].limit.task_id==22)//行车方向不变，通过目标点的task_id来判断是不是倒车入库那种
					{//ROS_INFO("[route_planner] : 1edge.limit.direct = 2;");
						edge.limit.direct = 2;
						//edge.limit.maxspeed = 0.5;
						//edge.limit.minspeed = -0.5;
					}
				}

				flag = true;
				tmp_edge = edge;
			}
		}

		if(flag){
			edge = tmp_edge;
			return true;
		}
		return false;
	}

	bool Planner::reconfigurePlan(const GeometryGraph& route_map, std::vector<int> pathpoint, RoutePath& plan)
	{
		plan.curves.clear();
        if (pathpoint.size() < 2) {
            current_fault_.trySet(PlanErrorCode::GP8001_INVALID_PATH_SIZE, "reconfigure_plan");
            current_fault_.put("path_size", pathpoint.size());
            current_fault_.put("minimum_path_size", 2);
            return false;
        }
        for (size_t i = 0; i < pathpoint.size(); ++i) {
            if (pathpoint[i] < 0 || pathpoint[i] >= static_cast<int>(route_map.nodes.size())) {
                current_fault_.trySet(PlanErrorCode::GP8002_PATH_NODE_OUT_OF_RANGE, "reconfigure_plan");
                current_fault_.put("path_position", i);
                current_fault_.put("node_index", pathpoint[i]);
                current_fault_.put("node_count", route_map.nodes.size());
                return false;
            }
        }

		plan.header.frame_id = "map";
		plan.header.stamp = routeStamp();
		double pathcost = 0;
		const bool has_selected_segments =
			selected_segments_.size() + 1 == pathpoint.size();
		for(unsigned int i=1; i < pathpoint.size(); i++){//将规划好的最短点序列放入一段一段的放入curve中，然后curve放入plan中
			Curve curve;//Curve为路网中的一段
			curve.type = 2;
			curve.resolution = 0.05;
			//此处起点坐标和终点坐标由startnode和endnode记录，此处直接复制原有边的points（主要是为了记录预录点）
			curve.startnode = route_map.nodes[pathpoint[i-1]];//当前路段的起点id
			curve.endnode = route_map.nodes[pathpoint[i]];//当前路段的尾点Id
			if(i != 1)
				curve.startnode.limit.id = 255;//中间点不进行节点限制操作
			if(i != pathpoint.size()-1 )
				curve.endnode.limit.id = 255;//中间点不进行节点限制操作
			Edge edgetmp;
			curve.limit.id = 255;
			LOG(INFO) << "pathpoint[i-1]" << pathpoint[i-1] << ", pathpoint[i]" << pathpoint[i];
			int preferred_edge_index = -1;
			int selected_drive_direct = 0;
			if(has_selected_segments) {
				const PathSegmentSelection& selected =
					selected_segments_[i - 1];
				if(selected.from != pathpoint[i - 1] || selected.to != pathpoint[i]) {
					current_fault_.trySet(PlanErrorCode::GP8005_PATH_RECONSTRUCTION_FAILED,
					                      "reconfigure_plan_segment_alignment");
					plan.curves.clear();
					return false;
				}
				preferred_edge_index = selected.route_edge_index;
				selected_drive_direct = selected.drive_direct;
				if(selected_drive_direct != 2 && selected_drive_direct != 3) {
					current_fault_.trySet(PlanErrorCode::GP3007_INVALID_EDGE_DIRECT,
					                      "reconfigure_plan_selected_direct");
					current_fault_.put("drive_direct", selected_drive_direct);
					plan.curves.clear();
					return false;
				}
			}
			if(getEdge(route_map, edgetmp, pathpoint[i-1], pathpoint[i],
			           preferred_edge_index))//根据搜索选中的原始边取得信息
			{
				if(has_selected_segments) {
					edgetmp.limit.direct = selected_drive_direct;
					if(edgetmp.limit.direct == 2 && back_speed_limite_) {
						edgetmp.limit.maxspeed = 0.5;
						edgetmp.limit.minspeed = -0.5;
					}
				}
				else if(edgetmp.limit.direct != 2) edgetmp.limit.direct = 3;
				else
				{
					if(back_speed_limite_)
					{
						edgetmp.limit.maxspeed = 0.5;
						edgetmp.limit.minspeed = -0.5;
					}
				}
				curve.type = edgetmp.type;//将边的信息放入curve中
				curve.id = edgetmp.id;
				curve.limit = edgetmp.limit;
				curve.params = edgetmp.params;
				pathcost += edgetmp.weight;
                if (edgetmp.weight >= 10000000.0) {
                    current_fault_.trySet(PlanErrorCode::GP8004_PATH_CONTAINS_BLOCKED_EDGE,
                                   "reconfigure_plan");
                    current_fault_.put("edge_id", edgetmp.id);
                    current_fault_.put("edge_weight", edgetmp.weight);
                    current_fault_.put("from_index", pathpoint[i - 1]);
                    current_fault_.put("to_index", pathpoint[i]);
                    plan.curves.clear();
                    return false;
                }
				curve.points = edgetmp.points;
				curve.orientations = edgetmp.orientations;
				curve.name = edgetmp.name;
				curve.limit.name = edgetmp.name;
				LOG(INFO) << "edge type: " << edgetmp.type << ", edge weight: " << edgetmp.weight << ", edge direct: " << edgetmp.limit.direct;
			}
			else
			{
                current_fault_.trySet(PlanErrorCode::GP8003_PATH_EDGE_MISSING, "reconfigure_plan");
                current_fault_.put("path_position", i - 1);
                current_fault_.put("from_index", pathpoint[i - 1]);
                current_fault_.put("to_index", pathpoint[i]);
                current_fault_.put("from_id", route_map.nodes[pathpoint[i - 1]].id);
                current_fault_.put("to_id", route_map.nodes[pathpoint[i]].id);
                plan.curves.clear();
                return false;
			}
			message(GP_SOURCE_LOCATION, MessageLevel::info, "@@@@@@@@@@@@@@  %s  %d",curve.endnode.id.c_str(),curve.endnode.limit.direct_fix);
			plan.curves.push_back(curve);//将当前路段的信息放入整体plan中
		}
		LOG(INFO) << "reconfigurePlan , path cost "<<pathcost;
		message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <1>reconfigurePlan, path cost %.1f",pathcost);
		if(plan.curves.size()>1)
		{
			if(d_plan_update_start_)
			{
				LOG(INFO) << "d_plan update start ";
				plan.curves[0].limit.direct = plan.curves[1].limit.direct;
			}
			if(d_plan_update_goal_)
			{
				LOG(INFO) << "d_plan update goal ";
				plan.curves[plan.curves.size() - 1].limit.direct = plan.curves[plan.curves.size() - 2].limit.direct;
			}
		}

		if(pathcost >= 10000000.0)
		{
			current_fault_.trySet(PlanErrorCode::GP8004_PATH_CONTAINS_BLOCKED_EDGE,
			               "reconfigure_plan");
			current_fault_.put("path_cost", pathcost);
			LOG(INFO) << "no plan we restore the route_map ";
			plan.curves.clear();
			return false;
		}
		for(int i=0;i<plan.curves.size();i++)
		{
			message(GP_SOURCE_LOCATION, MessageLevel::info, "[route_planner] : <2>path # %d:  (%.2f  %.2f  %.2f)  (%.2f  %.2f  %.2f)  %d  %d  %s",i,
			plan.curves[i].startnode.point.x,plan.curves[i].startnode.point.y,plan.curves[i].startnode.point.z,
			plan.curves[i].endnode.point.x,plan.curves[i].endnode.point.y,plan.curves[i].endnode.point.z,
			plan.curves[i].limit.direct,
			plan.curves[i].type,
			plan.curves[i].limit.name.c_str());
		}
		return true;
	}
	void check_route_direct(int direct, double yaw, std::vector<double> &v_direct)
	{
		v_direct.clear();
		if(direct > 99)//全向表示的方向值
        {
            DecodedDirect decoded;
            if(!decodeDirect(direct, decoded)) return;
            auto append_yaws = [&v_direct](int search_direct, double traversal_yaw) {
                int options[2] = {0, 0};
                const int count = driveDirectOptions(search_direct, options);
                for(int i = 0; i < count; ++i) {
                    double vehicle_yaw = traversal_yaw;
                    if(options[i] == SEARCH_DIRECT_REVERSE) vehicle_yaw += M_PI;
                    v_direct.push_back(vehicle_yaw);
                }
            };
            append_yaws(decoded.a_to_b, yaw);
            append_yaws(decoded.b_to_a, yaw + M_PI);
        }
        else//老方向值
        {
            if(direct == 1 || direct == 2)
            {
                v_direct.push_back(yaw);
				v_direct.push_back(yaw + M_PI);
            }
            else if(direct == 3)//正向
            {
                v_direct.push_back(yaw);
            }
            else if(direct == 4)//逆向
            {
                v_direct.push_back(yaw + M_PI);
            }
        }
	}
	double Planner::getmindis2edge(const GeometryGraph& route_map, const Edge& edge,Point pt, Point& closepoint, std::vector<double> &v_direct)
	{
		if(edge.type == 2)//边是线段
		{
			double dis;
			Geolib::Point dispoint;
			Point start, end;
			start = route_map.nodes[edge.start_node_id].point;
			end = route_map.nodes[edge.end_node_id].point;
			double line_yaw = atan2(end.y - start.y, end.x - start.x);
			Geolib::Line l(Geolib::Point(start.x, start.y),Geolib::Point(end.x, end.y));
			dis = disPoint2Line(l, Geolib::Point(pt.x,pt.y), dispoint);
			check_route_direct(edge.limit.direct,line_yaw,v_direct);
			closepoint.x = dispoint.x;
			closepoint.y = dispoint.y;
			double wid = edge.limit.lanewidth;
			if(wid <= 0.0) return dis;
			Point ptmp;
			for(int j=10086;j<edge.limit.left_lanenum;j++)
			{
				Geolib::Line ll = Geolib::verticalOffsetline(l, (j+1)*wid);
				double tmpdis = disPoint2Line(ll, Geolib::Point(pt.x,pt.y), dispoint);
				if(tmpdis <= edge.limit.lanewidth)tmpdis = 0;
				if(dis > tmpdis)
				{
					dis = tmpdis;
					if(chassistype_ == 20)
					{
						check_route_direct(edge.limit.direct,line_yaw,v_direct);
					}
				}
			}
			for(int j=10086;j<edge.limit.right_lanenum;j++)
			{
				Geolib::Line ll = Geolib::verticalOffsetline(l, -(j+1)*wid);
				double tmpdis = disPoint2Line(ll, Geolib::Point(pt.x,pt.y), dispoint);
				if(tmpdis <= edge.limit.lanewidth)tmpdis = 0;
				if(dis > tmpdis)
				{
					dis = tmpdis;
					if(chassistype_ == 20)
					{
						check_route_direct(edge.limit.direct,line_yaw,v_direct);
					}
				}
			}
			double all_length = Geolib::Point(start.x, start.y).distance(Geolib::Point(end.x, end.y));
			double start_length = dispoint.distance(Geolib::Point(start.x, start.y));
			double d_z = route_map.nodes[edge.end_node_id].point.z - route_map.nodes[edge.start_node_id].point.z;
			closepoint.z = route_map.nodes[edge.start_node_id].point.z + d_z*start_length/all_length;
			return dis;
		}
		if(edge.type == 3)//边是弧线
		{
			double dis;
			Geolib::Point dispoint;
			Point start, end, center;
			start = route_map.nodes[edge.start_node_id].point;
			end = route_map.nodes[edge.end_node_id].point;
			center.x = edge.params[0];
			center.y = edge.params[1];
			Geolib::Arc arc(Geolib::Point(center.x,center.y),edge.params[2],Geolib::Point(start.x,start.y),Geolib::Point(end.x,end.y));
			dis = disPoint2Arc(arc, Geolib::Point(pt.x,pt.y), dispoint);
			closepoint.x = dispoint.x;
			closepoint.y = dispoint.y;
			double wid = edge.limit.lanewidth;
			if(wid <= 0.0) return dis;
			for(int j=10086;j<edge.limit.left_lanenum;j++)
			{
				Geolib::Arc arc2 = Geolib::verticalOffsetArc(arc, (j+1)*wid);
				double tmpdis = disPoint2Arc(arc2, Geolib::Point(pt.x,pt.y), dispoint);
				if(tmpdis <= edge.limit.lanewidth)tmpdis = 0;
				if(dis > tmpdis)
				{
					dis = tmpdis;
				}
			}
			for(int j=10086;j<edge.limit.right_lanenum;j++)
			{
				Geolib::Arc arc2 = Geolib::verticalOffsetArc(arc, -(j+1)*wid);
				double tmpdis = disPoint2Arc(arc2, Geolib::Point(pt.x,pt.y), dispoint);
				if(tmpdis <= edge.limit.lanewidth)tmpdis = 0;
				if(dis > tmpdis)
				{
					dis = tmpdis;
				}
			}

			return dis;
		}
		if(edge.limit.plan_type == 1)//自由规划
		{
			//此处用于自由规划，但是仍要考虑到线距离，避免出现和其他边混淆的情况
		}
		if(edge.type == 1)//多点组成的边
		{
			double mindis = 1000000.0;
			for(int i=0;i<edge.points.size();i++)
			{
				double dis = sqrt((pt.x - edge.points[i].x)*(pt.x - edge.points[i].x) + (pt.y - edge.points[i].y)*(pt.y - edge.points[i].y));
				if(mindis > dis)
				{
					mindis = dis;
					closepoint = edge.points[i];
					if(chassistype_ == 20)
					{
						double line_yaw = yawFromQuat(edge.orientations[i]);
						check_route_direct(edge.limit.direct,line_yaw,v_direct);
					}
				}
			}
			return mindis;
		}
		return 100000.0;
	}
    bool Planner::updatepointcloudobstacle(GeometryGraph& route_map,
        std::vector<int>, const Pose&)
    {
        is_graph_change_ = true;
        clearObstacleMarker();
        std::size_t closed=0;
        for (auto& edge : route_map.edges) {
            if (edge.weight < 10000000.0 && checkedgebypointcloud(route_map, edge)) {
                const double previous_weight=edge.weight;
                edge.weight = 10000000000000.0;
                ++closed;
                LOG(INFO) << "GP_REPLAN_CLOSE edge=" << edge.id
                          << " start=" << edge.start_node_id << " end=" << edge.end_node_id
                          << " previous_weight=" << previous_weight;
                message(GP_SOURCE_LOCATION, MessageLevel::info, "replan close edge %s", edge.id.c_str());
            }
        }
        LOG(INFO) << "GP_REPLAN_SUMMARY map_source=current_request nodes=" << route_map.nodes.size()
                  << " edges=" << route_map.edges.size() << " obstacle_points=" << obs_points_.size()
                  << " newly_closed=" << closed;
        return true;
    }
    bool Planner::checkedgebypointcloud(const GeometryGraph& graph,
                                             const Edge& edge)
    {
        for (const auto& obstacle : obs_points_) {
            Point point; point.x=obstacle.x; point.y=obstacle.y;
            if (projectRoad(graph, edge, point).valid) return true;
        }
        return false;
    }
	void Planner::getmindis2node(GeometryGraph& route_map, const Point& pt, Point& nearpoint, double& mindis, int& index)
	{
		double dis1 = 10000000000000.0;
		int nearby_id = -1;
		std::vector<Geolib::Point> all_nodes;
		std::vector<int> all_index;
		for(int i=0;i<route_map.nodes.size();i++)
		{
			if(route_map.nodes[i].name == "stop" || route_map.nodes[i].limit.task_id == 2)
				continue;
			if(route_map.nodes[i].name == "wait")
				continue;
			if(route_map.nodes[i].name == "whistle")
				continue;
			if(route_map.nodes[i].name.size()>3&&route_map.nodes[i].name[0] == 'a' && route_map.nodes[i].name[1] == 'r' && route_map.nodes[i].name[2] == 'm')
            	continue;
			all_nodes.push_back(Geolib::Point(route_map.nodes[i].point.x, route_map.nodes[i].point.y));
			all_index.push_back(i);
		}
		for(int i=0;i<route_map.edges.size();i++)
		{
			Edge edge = route_map.edges[i];
			double wid = edge.limit.lanewidth;
			if(wid <= 0.0) continue;
			if(edge.type == 2)//边是线段
			{
				Point start, end;
				start = route_map.nodes[edge.start_node_id].point;
				end = route_map.nodes[edge.end_node_id].point;
				Geolib::Line l(Geolib::Point(start.x, start.y),Geolib::Point(end.x, end.y));
				for(int j=10086;j<edge.limit.left_lanenum;j++)
				{
					Geolib::Line ll = Geolib::verticalOffsetline(l, (j+1)*wid);
					all_nodes.push_back(ll.start_);
					all_nodes.push_back(ll.end_);
					all_index.push_back(edge.start_node_id);
					all_index.push_back(edge.end_node_id);
				}
				for(int j=10086;j<edge.limit.right_lanenum;j++)
				{
					Geolib::Line ll = Geolib::verticalOffsetline(l, -(j+1)*wid);
					all_nodes.push_back(ll.start_);
					all_nodes.push_back(ll.end_);
					all_index.push_back(edge.start_node_id);
					all_index.push_back(edge.end_node_id);
				}
			}
			if(edge.type == 3)//边是弧线
			{
				Point start, end, center;
				start = route_map.nodes[edge.start_node_id].point;
				end = route_map.nodes[edge.end_node_id].point;
				center.x = edge.params[0];
				center.y = edge.params[1];
				Geolib::Arc arc(Geolib::Point(center.x,center.y),edge.params[2],Geolib::Point(start.x,start.y),Geolib::Point(end.x,end.y));
				for(int j=10086;j<edge.limit.left_lanenum;j++)
				{
					Geolib::Arc arc2 = Geolib::verticalOffsetArc(arc, (j+1)*wid);
					all_nodes.push_back(arc2.start_);
					all_nodes.push_back(arc2.end_);
					all_index.push_back(edge.start_node_id);
					all_index.push_back(edge.end_node_id);
				}
				for(int j=10086;j<edge.limit.right_lanenum;j++)
				{
					Geolib::Arc arc2 = Geolib::verticalOffsetArc(arc, -(j+1)*wid);
					all_nodes.push_back(arc2.start_);
					all_nodes.push_back(arc2.end_);
					all_index.push_back(edge.start_node_id);
					all_index.push_back(edge.end_node_id);
				}
			}
		}
		for(int j=0;j<all_nodes.size();j++)
		{
			double tmpdis = sqrt((pt.x - all_nodes[j].x)*(pt.x - all_nodes[j].x)+(pt.y - all_nodes[j].y)*(pt.y - all_nodes[j].y));
			if(dis1 > tmpdis)
			{
				dis1 = tmpdis;
				nearpoint.x = all_nodes[j].x;
				nearpoint.y = all_nodes[j].y;
				nearpoint.z = route_map.nodes[all_index[j]].point.z;
				nearby_id = all_index[j];
			}
		}
		mindis = dis1;
		index = nearby_id;
	}
	double get_dyaw(double yawrobot, double yawgoal)
	{
		while(yawrobot < 0) yawrobot += 2*M_PI;
		while(yawrobot > 2*M_PI) yawrobot -= 2*M_PI;
		while(yawgoal < 0) yawgoal += 2*M_PI;
		while(yawgoal > 2*M_PI) yawgoal -= 2*M_PI;

		double diffyaw = fabs(yawrobot - yawgoal);
		double diffyaw2 = fabs(diffyaw - 2*M_PI);
		if(diffyaw > diffyaw2)
			return diffyaw2;
		return diffyaw;
	}
    bool Planner::updateGraph(GeometryGraph& graph,
        const Pose& pose, int& node_index, bool is_start,
        PlanErrorCode off_graph_code)
    {
        const auto began = std::chrono::steady_clock::now();
        node_index = -1;
        current_edge_index_ = update_start_id_ = update_end_id_ = -1;
        const auto invalid = validateRouteMap(graph, "road_attachment");
        if (!invalid.ok()) {
            current_fault_.adopt(invalid);
            LOG(ERROR) << "GP_ATTACH invalid_map " << invalid.format();
            return false;
        }
        double best_score = std::numeric_limits<double>::infinity();
        int selected = -1;
        RoadProjection best;
        std::size_t candidates=0, outside=0, direction_closed=0;
        for (std::size_t i=0; i<graph.edges.size(); ++i) {
            const auto projection = projectRoad(graph, graph.edges[i], pose.position);
            if (!projection.valid) {++outside; continue;}
            std::vector<double> headings;
            check_route_direct(graph.edges[i].limit.direct, projection.yaw, headings);
            if (headings.empty()) {++direction_closed; continue;}
            ++candidates;
            double score = projection.distance;
            if (chassistype_ == 20 && is_start) {
                score = std::numeric_limits<double>::infinity();
                for (double heading : headings) {
                    score = std::min(score, projection.distance/0.5 +
                        get_dyaw(yawFromQuat(pose.orientation), heading)/0.05);
                }
            }
            if (score < best_score) {best_score=score; selected=i; best=projection;}
        }
        if (selected < 0) {
            current_fault_.trySet(off_graph_code, "road_attachment");
            current_fault_.put("point_x", pose.position.x);
            current_fault_.put("point_y", pose.position.y);
            current_fault_.put("is_start", is_start);
            LOG(WARNING) << "GP_ATTACH result=no_candidate role=" << (is_start?"start":"goal")
                         << " edges=" << graph.edges.size() << " outside=" << outside
                         << " direction_closed=" << direction_closed << " " << current_fault_.format();
            return false;
        }
        const auto edge = graph.edges[selected];
        try {node_index = attachRoad(graph, selected, best, update_edge_dis_);}
        catch (const std::length_error&) {
            current_fault_.trySet(PlanErrorCode::GP3003_TOO_MANY_MAP_NODES, "road_attachment");
            return false;
        }
        if (node_index != edge.start_node_id && node_index != edge.end_node_id) {
            current_edge_index_ = selected;
            update_start_id_ = edge.start_node_id;
            update_end_id_ = edge.end_node_id;
            LOG(INFO) << "GP_SPLIT edge=" << edge.id << " fraction=" << best.fraction
                      << " original_weight=" << edge.weight << " first_weight=" << graph.edges[selected].weight
                      << " second_weight=" << graph.edges.back().weight
                      << " permanent_closed=" << (edge.weight>=10000000.0);
        }
        const double elapsed_ms=std::chrono::duration<double,std::milli>(
            std::chrono::steady_clock::now()-began).count();
        LOG(INFO) << "GP_ATTACH result=accepted role=" << (is_start?"start":"goal")
                  << " candidates=" << candidates << " outside=" << outside
                  << " direction_closed=" << direction_closed << " edge=" << edge.id
                  << " score=" << best_score << " distance=" << best.distance
                  << " left=" << (edge.limit.left_lanenum+.5)*edge.limit.lanewidth
                  << " right=" << (edge.limit.right_lanenum+.5)*edge.limit.lanewidth
                  << " projection=(" << best.point.x << "," << best.point.y << ") node=" << node_index
                  << " action=" << (current_edge_index_>=0?"split":"snap")
                  << " elapsed_ms=" << elapsed_ms;
        return true;
    }

}  // namespace gp_core
