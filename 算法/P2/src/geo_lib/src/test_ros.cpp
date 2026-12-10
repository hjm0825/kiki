/*
 * Copyright (c) 2008, Willow Garage, Inc.
 * All rights reserved.
 *
 * Redistribution and use in source and binary forms, with or without
 * modification, are permitted provided that the following conditions are met:
 *
 *     * Redistributions of source code must retain the above copyright
 *       notice, this list of conditions and the following disclaimer.
 *     * Redistributions in binary form must reproduce the above copyright
 *       notice, this list of conditions and the following disclaimer in the
 *       documentation and/or other materials provided with the distribution.
 *     * Neither the name of the Willow Garage, Inc. nor the names of its
 *       contributors may be used to endorse or promote products derived from
 *       this software without specific prior written permission.
 *
 * THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS "AS IS"
 * AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT LIMITED TO, THE
 * IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS FOR A PARTICULAR PURPOSE
 * ARE DISCLAIMED. IN NO EVENT SHALL THE COPYRIGHT OWNER OR CONTRIBUTORS BE
 * LIABLE FOR ANY DIRECT, INDIRECT, INCIDENTAL, SPECIAL, EXEMPLARY, OR
 * CONSEQUENTIAL DAMAGES (INCLUDING, BUT NOT LIMITED TO, PROCUREMENT OF
 * SUBSTITUTE GOODS OR SERVICES; LOSS OF USE, DATA, OR PROFITS; OR BUSINESS
 * INTERRUPTION) HOWEVER CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN
 * CONTRACT, STRICT LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE)
 * ARISING IN ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
 * POSSIBILITY OF SUCH DAMAGE.
 */

/* Author: Brian Gerkey */

#include <stdio.h>
#include <stdlib.h>
#include <libgen.h>
#include <fstream>

#include <ros/ros.h>
#include <ros/console.h>
#include <geo_lib/geo_ulti.h>
#include <boost/algorithm/string.hpp>
#include <boost/thread.hpp>
#include <nav_msgs/Path.h>

#include <geometry_msgs/PoseStamped.h>
#include <nav_msgs/Odometry.h>

#include <tf/tf.h>
#include <tf/transform_broadcaster.h>
#include <tf/transform_datatypes.h>
#include <tf/transform_listener.h>
#include <tf/LinearMath/Quaternion.h>
#include <visualization_msgs/MarkerArray.h>

// #include <CGAL/basic.h>
// #include <CGAL/minkowski_sum_2.h>
// #include <list>

// #include <CGAL/Exact_predicates_exact_constructions_kernel.h>
// #include <CGAL/Boolean_set_operations_2.h>
// #include <CGAL/approximated_offset_2.h>
// #include <CGAL/Gps_circle_segment_traits_2.h>
// #include <CGAL/General_polygon_set_2.h>
// #include <CGAL/Small_side_angle_bisector_decomposition_2.h>

// typedef CGAL::Exact_predicates_exact_constructions_kernel Kernel;
// typedef CGAL::Gps_circle_segment_traits_2<Kernel>         Traits;

// typedef CGAL::General_polygon_set_2<Traits>               Polygon_set_2t;
// typedef Traits::Polygon_2                                 Polygon_2t;
// typedef Traits::Polygon_with_holes_2                      Polygon_with_holes_2t;

// typedef Kernel::Point_2                            Point_2;
// typedef CGAL::Polygon_2<Kernel>                    Polygon_2;
// typedef CGAL::Polygon_with_holes_2<Kernel>         Polygon_with_holes_2;
// typedef std::list<Polygon_with_holes_2>            Pgn_with_holes_2_container;

using namespace Geolib;
ros::Publisher pub_area_markers_, pub_point_markers_, pub_line_markers_, pub_arc_markers_;
ros::Publisher clothoidpathpub;
bool usebezier = true;
bool useclothoid = true;

// Polygon_2 newpoints;
std::vector<Point> hallpoints;

void showpoints(std::vector<Point> points);
void showlines(std::vector<Point> points);
void showlines(std::vector<Line> lines);
void showarcs(std::vector<Arc> arcs);
void showarea(std::vector<std::vector<Point>> areas);
void showtext(geometry_msgs::Pose pose, std::string text);

void recordCB(const geometry_msgs::PointStamped::ConstPtr &goal)
{
	// newpoints.push_back(Point_2(goal->point.x, goal->point.y));
	hallpoints.push_back(Point(goal->point.x, goal->point.y));
	showpoints(hallpoints);
}
void startCB(const geometry_msgs::PointStamped::ConstPtr &goal)
{
	ROS_INFO("geo_lib:  %lu", hallpoints.size());
	GeoBezier bes(hallpoints);
	std::vector<Point> pss = bes.innerCom(0.05);
	// for(double t=0.0;t<=1;t+=0.01)
	// {
	// 	hallpoints.push_back(bes.getPoint(t));
	// }
	showpoints(pss);
	// newpoints.clear();
	hallpoints.clear();
	ROS_INFO("geo_lib:  %lu", hallpoints.size());
	return;
	// Arc arc;
	// creatArcFromcrossLine(hallpoints[0], hallpoints[1], hallpoints[2],1,arc);
	// std::vector<Arc> arcs;
	// arcs.push_back(arc);
	// showarcs(arcs);

	// hallpoints.clear();
	//  ArcLengthSpline curve;
	//  curve.gen2DSpline(hallpoints);
	//  double length_curve = curve.getLength();
	//  for(double i =0.0; i< length_curve; i+= 0.05)
	//  {
	//  	Geolib::Point p1 = curve.getGeoPostion(i - 0.05);
	//      Geolib::Point p2 = curve.getGeoPostion(i);
	//  	Geolib::Point p3 = curve.getGeoDerivative(i);

	//     double yaw = atan2(p2.y - p1.y, p2.x - p1.x);
	// 	ROS_INFO("yaw:  %.2f     %.2f",yaw, p3.y/p3.x);
	// 	hallpoints.push_back(curve.getGeoPostion(i));
	// }
	showpoints(hallpoints);
	// newpoints.clear();
	hallpoints.clear();
}
int main(int argc, char **argv)
{
	ros::init(argc, argv, "georostest");
	ros::NodeHandle nh;
	pub_area_markers_ = nh.advertise<visualization_msgs::Marker>("/geo_lib/area", 1, true);
	pub_point_markers_ = nh.advertise<visualization_msgs::Marker>("/geo_lib/point", 1, true);
	pub_line_markers_ = nh.advertise<visualization_msgs::Marker>("/geo_lib/line", 1, true);
	pub_arc_markers_ = nh.advertise<visualization_msgs::Marker>("/geo_lib/arc", 1, true);
	ros::Subscriber record_sub_ = nh.subscribe<geometry_msgs::PointStamped>("/record", 1, recordCB);
	ros::Subscriber start_sub_ = nh.subscribe<geometry_msgs::PointStamped>("/start", 1, startCB);
	ros::Rate rate(1.0);
	std::vector<Point> points;
	std::vector<Line> lines;
	std::vector<Arc> arcs;
	std::vector<std::vector<Point>> areas;
	while (nh.ok())
	{
		rate.sleep();
		try
		{
			// std::vector<Point> area;
			// Point pt;
			// pt= Point(0,0);
			// area.push_back(pt);
			// pt = Point(1,-0.5);
			// area.push_back(pt);
			// pt = Point(4,5);
			// area.push_back(pt);
			// pt = Point(0.5,3);
			// area.push_back(pt);
			// areas.push_back(area);
			// areas.push_back(zoomPolygon(area,1));
			// areas.push_back(zoomPolygon(area,2));
			// showarea(areas);
			// Geolib::Point pstart, pend, pcenter,pt;

			Arc arc(Point(5, 5), -5, Point(5, 10), Point(10, 5));
			// Arc arc(Point(67.67, -32.44), 5,Point(64.80, -32.53),Point(67.63, -35.30));
			arcs.push_back(arc);
			showarcs(arcs);
		}
		catch (std::runtime_error &e)
		{
			ROS_ERROR("geo_lib exception: %s", e.what());
			return -1;
		}
		ros::spinOnce();
	}
	return 1;
}
void showpoints(std::vector<Point> points)
{
	visualization_msgs::Marker marker;
	marker.header.frame_id = "map";
	marker.header.stamp = ros::Time::now();
	marker.id = 0;
	marker.type = visualization_msgs::Marker::SPHERE_LIST;
	marker.action = visualization_msgs::Marker::ADD;
	marker.scale.x = 0.25;
	marker.scale.y = 0.25;
	marker.scale.z = 0.25;
	marker.color.a = 1.0; // Don't forget to set the alpha!
	marker.color.r = 1.0;
	marker.color.g = 0.0;
	marker.color.b = 0.0;
	for (int i = 0; i < points.size(); i++)
	{
		geometry_msgs::Point pt;
		pt.x = points[i].x;
		pt.y = points[i].y;
		marker.points.push_back(pt);
	}
	pub_point_markers_.publish(marker);
}
void showlines(std::vector<Point> points)
{
	visualization_msgs::Marker marker;
	marker.header.frame_id = "map";
	marker.header.stamp = ros::Time::now();
	marker.id = 0;
	marker.type = visualization_msgs::Marker::LINE_LIST;
	marker.action = visualization_msgs::Marker::ADD;
	marker.scale.x = 0.15;
	marker.scale.y = 0.15;
	marker.scale.z = 0.15;
	marker.color.a = 1.0;
	marker.color.r = 0.0;
	marker.color.g = 1.0;
	marker.color.b = 0.0;
	for (int i = 0; i < points.size(); i++)
	{
		geometry_msgs::Point pt;
		pt.x = points[i].x;
		pt.y = points[i].y;
		marker.points.push_back(pt);
	}
	pub_line_markers_.publish(marker);
}
void showlines(std::vector<Line> lines)
{
	std::vector<Point> points;
	for (int i = 0; i < lines.size(); i++)
	{
		if (lines[i].issegment_)
		{
			points.push_back(lines[i].start_);
			points.push_back(lines[i].end_);
		}
	}
	showlines(points);
}
void showarcs(std::vector<Arc> arcs)
{
	visualization_msgs::Marker marker;
	marker.header.frame_id = "map";
	marker.header.stamp = ros::Time::now();
	marker.id = 0;
	marker.type = visualization_msgs::Marker::SPHERE_LIST;
	marker.action = visualization_msgs::Marker::ADD;
	marker.scale.x = 0.15;
	marker.scale.y = 0.15;
	marker.scale.z = 0.15;
	marker.color.a = 1.0; // Don't forget to set the alpha!
	marker.color.r = 0.0;
	marker.color.g = 1.0;
	marker.color.b = 0.0;
	for (int i = 0; i < arcs.size(); i++)
	{
		for (double t = 0; t < 1; t += 0.01)
		{
			Point pt = arcs[i].getPointAt(t);
			geometry_msgs::Point ptmp;
			ptmp.x = pt.x;
			ptmp.y = pt.y;
			marker.points.push_back(ptmp);
		}
	}
	pub_arc_markers_.publish(marker);
}
void showarea(std::vector<std::vector<Point>> areas)
{
	visualization_msgs::Marker marker;
	marker.header.frame_id = "map";
	marker.header.stamp = ros::Time::now();
	marker.id = 0;
	marker.type = visualization_msgs::Marker::LINE_LIST;
	marker.action = visualization_msgs::Marker::ADD;
	marker.scale.x = 0.05;
	marker.scale.y = 0.05;
	marker.scale.z = 0.05;
	marker.color.a = 1.0;
	marker.color.r = 0.0;
	marker.color.g = 1.0;
	marker.color.b = 1.0;
	for (auto area : areas)
	{
		Point end = area[area.size() - 1];
		if (end.fuzzyEquals(area[0]))
		{
		}
		else
		{
			area.push_back(area[0]);
		}

		for (int i = 1; i < area.size(); i++)
		{
			geometry_msgs::Point pt;
			pt.x = area[i - 1].x;
			pt.y = area[i - 1].y;
			marker.points.push_back(pt);
			pt.x = area[i].x;
			pt.y = area[i].y;
			marker.points.push_back(pt);
		}
	}

	pub_area_markers_.publish(marker);
}