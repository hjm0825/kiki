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

// The >> operator disappeared in yaml-cpp 0.5, so this function is
// added to provide support for code written under the yaml-cpp 0.3 API.
using namespace Geolib;
ros::Publisher bezierpathpub;
ros::Publisher clothoidpathpub;
bool usebezier = true;
bool useclothoid = true;
void pythonpathCB(const nav_msgs::Path::ConstPtr &pythonpath)
{
	ROS_INFO("got path");
	int n = pythonpath->poses.size();
	nav_msgs::Path gui_path;
	gui_path.header.frame_id = "/map";
	geometry_msgs::PoseStamped posemsg;
	posemsg.header.frame_id = "/map";
	if (useclothoid)
	{
		std::vector<Point> res, controls;
		res.push_back(Point(pythonpath->poses[0].pose.position.x, pythonpath->poses[0].pose.position.y));
		res.push_back(Point(pythonpath->poses[1].pose.position.x, pythonpath->poses[1].pose.position.y));
		res.push_back(Point(pythonpath->poses[n - 2].pose.position.x, pythonpath->poses[n - 2].pose.position.y));
		res.push_back(Point(pythonpath->poses[n - 1].pose.position.x, pythonpath->poses[n - 1].pose.position.y));
		for (int i = 2; i < n - 2; i++)
		{
			controls.push_back(Point(pythonpath->poses[i].pose.position.x, pythonpath->poses[i].pose.position.y));
		}
		std::vector<Point> points2 = comcurvefun(0.3, res, controls);
		for (int i = 0; i < points2.size(); i++)
		{
			posemsg.pose.position.x = points2[i].x;
			posemsg.pose.position.y = points2[i].y;
			posemsg.pose.orientation = tf::createQuaternionMsgFromYaw(points2[i].th);
			gui_path.poses.push_back(posemsg);
			// fprintf(fp,"%d %.4f %.4f 255 0 0\n",i,points2[i].x, points2[i].y);
			// printf("%d %.4f %.4f %.4f\n",i,points[i].x, points[i].y, fitpi(points[i].th));
		}
		clothoidpathpub.publish(gui_path);
	}
	gui_path.poses.clear();
	if (usebezier)
	{
		std::vector<Point> controls;
		for (int i = 0; i < n; i++)
		{
			controls.push_back(Point(pythonpath->poses[i].pose.position.x, pythonpath->poses[i].pose.position.y));
		}
		// std::vector<Point> points2 = comcurvefun(0.3,res,controls);
		std::vector<Point> points2 = beziersimplesmooth(controls, 0.05);
		for (int i = 0; i < points2.size(); i++)
		{
			posemsg.pose.position.x = points2[i].x;
			posemsg.pose.position.y = points2[i].y;
			posemsg.pose.orientation = tf::createQuaternionMsgFromYaw(points2[i].th);
			gui_path.poses.push_back(posemsg);
			// fprintf(fp,"%d %.4f %.4f 255 0 0\n",i,points2[i].x, points2[i].y);
			// printf("%d %.4f %.4f %.4f\n",i,points[i].x, points[i].y, fitpi(points[i].th));
		}
		bezierpathpub.publish(gui_path);
	}

	// FILE *fp = fopen("/home/zhang/test.txt","wt");
	// for(int i=0;i<points2.size();i++)
	// {
	// 	fprintf(fp,"%d %.4f %.4f %.4f 255 0 0\n",i,points2[i].x, points2[i].y, points2[i].th);
	// 	//printf("%d %.4f %.4f %.4f\n",i,points[i].x, points[i].y, fitpi(points[i].th));
	// }
	// fclose(fp);

	return;
}

double fitpi(double yaw)
{
	while (yaw >= M_PI)
		yaw -= 2 * M_PI;
	while (yaw < -M_PI)
		yaw += 2 * M_PI;
	return yaw;
}
int main(int argc, char **argv)
{
	Geolib::Point pa(-878.89, 224.06), pb(-886.84, 208.30), pt(-887.44, 207.61), dispoint;
	// Geolib::Point pa(0.0, 0.0), pb(10.0, 0.0), pt(3.0,  0.1), dispoint;
	double dis = disPoint2Line(Geolib::Line(pa, pb), pt, dispoint);
	printf("%.2f  %.2f  %.2f\n", dis, dispoint.x, dispoint.y);
	return 1;
}
int main343(int argc, char **argv)
{
	Geolib::Point pa(0, 0, 0.25 * M_PI), pb(1, 1, 1.25 * M_PI);
	printf("%.2f  %.2f\n", pa.paralPoint(1).x, pa.paralPoint(1).y);
	printf("%.2f  %.2f\n", pa.paralPoint(-1.0).x, pa.paralPoint(-1.0).y);
	double dx = -7.0, dy = 20.0;
	double th = 15 * M_PI / 180;
	Geolib::Point pc(0, 0), ps(0, 3), pe(10, 5);
	pe.x = 3 * sin(th);
	pe.y = 3 * cos(th);
	printf("th:%.4f   %.2f  %.2f\n", th, pe.x, pe.y);
	for (int i = 0; i < 24; i++)
	{
		ps.x = 3 * sin(th * i);
		ps.y = 3 * cos(th * i);
		ps.th = atan2(ps.y, ps.x);

		pe.x = 3 * sin(th * (i + 1));
		pe.y = 3 * cos(th * (i + 1));
		pe.th = atan2(pe.y, pe.x);

		Geolib::Point pm1 = ps.verticalPoint(-0.3);
		Geolib::Point pm2 = pe.verticalPoint(0.3);
		printf("%.3f %.3f\n", ps.x + dx, ps.y + dy);
		printf("***   %.3f %.3f\n", pm1.x + dx, pm1.y + dy);
		printf("***   %.3f %.3f\n", pm2.x + dx, pm2.y + dy);
		// std::vector<Geolib::Point> control_points;
		// control_points.push_back(ps);
		// control_points.push_back(pm1);
		// control_points.push_back(pm2);
		// control_points.push_back(pe);
		// Geolib::GeoBezier bes(control_points);
		// std::vector<Geolib::Point> pss = bes.innerCom(0.05);
		// for(int i=0;i<pss.size();i++)
		// {
		// 	double dis = sqrt(pss[i].x*pss[i].x + pss[i].y*pss[i].y);
		// 	printf("%d:  %.2f %.2f %.2f\n",i,pss[i].x,pss[i].y,dis);
		// }
	}
	// Geolib::Point pm1 = ps.verticalPoint(-0.3);
	// Geolib::Point pm2 = pe.verticalPoint(0.3);

	// std::vector<Geolib::Point> control_points;
	// control_points.push_back(ps);
	// control_points.push_back(pm1);
	// control_points.push_back(pm2);
	// control_points.push_back(pe);
	// Geolib::GeoBezier bes(control_points);
	// std::vector<Geolib::Point> pss = bes.innerCom(0.05);
	// for(int i=0;i<pss.size();i++)
	// {
	// 	double dis = sqrt(pss[i].x*pss[i].x + pss[i].y*pss[i].y);
	// 	printf("%d:  %.2f %.2f %.2f\n",i,pss[i].x,pss[i].y,dis);
	// }

	return 1;
}
int main2(int argc, char **argv)
{
	std::vector<Point> polygon, ress;

	polygon.push_back(Point(11.53, 22.29));
	polygon.push_back(Point(7.56, 15.33));
	polygon.push_back(Point(15.69, 15.33));
	// polygon.push_back(Point(-1.0, 1.0));
	// ress = zoomPolygon(polygon,1.0);
	for (int i = 0; i < ress.size(); i++)
	{
		printf("%d (%.2f %.2f)\n", i, ress[i].x, ress[i].y);
	}
	return 1;
	std::vector<double> coe{0.0, 0.1, 0.1};
	PolynomialSpiral spiral(Point(0.0, 0.0, 0.0), coe, 5.0);
	FILE *fp1 = fopen("poly.txt", "wt");

	for (double i = 0; i < 5.0; i += 0.1)
	{
		Point pt;
		double curve;
		pt = spiral.CalculatePosture2D(i, curve);
		printf("%.4f %.4f %.4f %.4f\n", pt.x, pt.y, fitpi(pt.th), curve);
		fprintf(fp1, "%.4f %.4f\n", pt.x, pt.y);
	}

	fclose(fp1);
	ros::init(argc, argv, "geotest");
	// std::vector<Geolib::Point> geopath ,smothpath;
	// geopath.push_back(Geolib::Point(4,8));
	//   geopath.push_back(Geolib::Point(4,4));
	//   geopath.push_back(Geolib::Point(8,4));
	//   geopath.push_back(Geolib::Point(8,8));
	// ROS_INFO("12");
	// smothpath = Geolib::beziersmooth(Point(4,8),Point(4,4),Point(8,4));
	// for(int i=0;i<20;i++)
	// {
	//   ROS_INFO("%d  %.2f %.2f",i,smothpath[i].x,smothpath[i].y);
	// }
	// ROS_INFO("13  %d",smothpath.size());

	if (1)
	{
		ros::NodeHandle nh;
		ros::Subscriber pythonpath_sub_ = nh.subscribe<nav_msgs::Path>("/pythonpath", 1, pythonpathCB);
		clothoidpathpub = nh.advertise<nav_msgs::Path>("/clothoidplan", 1);
		bezierpathpub = nh.advertise<nav_msgs::Path>("/bezierplan", 1);
		ros::spin();
		return 0;
	}
	// Point pcenter(0,0),pstart(1,0),pend(0,1);
	// // Geolib::Arc arc(pcenter,-1,pstart,pend);
	// // Geolib::Arc arc2(pcenter,-1,pstart,pend);
	// Point s1(5,0), e1(4,0),s2(0,5),e2(0,4);
	// Geolib::Arc arc;
	// creatArcFromcrossLine(s1,e1,s2,e2,1,arc);
	// creatArcFromcrossLine(s1,Point(0,0),s2,1,arc);
	// for(double t = 0; t< 1;t+= 0.02 )
	// {
	//   Point pt = arc.getPointAt(t);
	//   printf("%.2f: %.2f %.2f yaw:%.2f \n",t,pt.x,pt.y,arc.getYawAt(t));
	// }
	// Line l1(Point(0,0),Point(-1,0));
	// Line l2(Point(4,1),Point(4,5));
	// Line lt;
	// getAngularBisector(l1,l2,lt);
	// lt.printfLine();
	std::vector<Point> res, controls;
	res.push_back(Point(8, 9));
	res.push_back(Point(8, 8));
	res.push_back(Point(2, 2));
	res.push_back(Point(1, 2));

	controls.push_back(Point(3.88, 2.47));
	controls.push_back(Point(5.28, 3.3));
	controls.push_back(Point(6.8, 4.84));
	controls.push_back(Point(7.64, 6.14));
	controls.push_back(Point(7.94, 7.09));
	std::vector<Point> points2 = comcurvefun(0.3, res, controls);

	FILE *fp = fopen("test.txt", "wt");
	for (int i = 0; i < points2.size(); i++)
	{
		fprintf(fp, "%.4f %.4f %.4f 255 0 0\n", points2[i].x, points2[i].y, fitpi(points2[i].th));
		// printf("%d %.4f %.4f %.4f\n",i,points[i].x, points[i].y, fitpi(points[i].th));
	}
	fclose(fp);
	return 1;

	// for(double t = 0; t< 1.57;t+= 0.0157 )
	// {

	//   printf("%.2f: %.2f %.2f 0 255 0 \n",t,cos(t),sin(t));
	// }
	return 0;
	// Line ll1(Point(34,33.5),Point(48.08,43.84));
	// Line ll2(Point(36.88,43.2),Point(45.11,34.15));
	// //::Line l2(1,0,0);

	// //Arc arc;
	// //greatArcFrom3Point(start,mid,end,arc);
	// Point pt1(-1,0), pt2(1,1), pt3;
	// double dis = disPoint2Line(Line(pt1,pt2),Point(-1,-1),pt3);
	// getCrossPoint(ll1,ll2,pt3);
	// printf("%.2f (%.2f %.2f)\n",dis,pt3.x,pt3.y);
	// //return 1;
	// //printf("%.2f %.2f\n",arc.center_.x,arc.center_.y);
	// //Point p1(1,1), p2(-1,1), p3(-1,-1), p4(1,-1);
	// Point p1(2,0), p2(0,2), p3(-2,0), p4(0,-2);
	// Arc arc(Point(0,0),1,Point(1,0.3),Point(1,-0.3));
	// Point start(6.2,39),mid(17.5,26),end(25,42);
	// creatArcFromcrossLine(start,end,mid,1,arc);
	// printf("%.2f %.2f  end %.2f %.2f\n",arc.start_.x,arc.start_.y,arc.end_.x,arc.end_.y);

	// double minyaw = arc.start_yaw_;//std::max(arc.start_yaw_,arc.end_yaw_);
	// double maxyaw = arc.end_yaw_;//std::min(arc.start_yaw_,arc.end_yaw_);
	// for(double t = minyaw; t< maxyaw;t+= 0.1 )
	// {
	//   Point pt = arc.getPointAt(t);
	//   printf("%.2f: %.2f %.2f\n",t,pt.x,pt.y);
	// }
	// Line lt1(start,mid);
	// for(double t = start.x;t<mid.x;t+= 0.1)
	// {
	//   Point pt = lt1.getPointAt(t);// .getPointAt(t);
	//   printf("%.2f: %.2f %.2f\n",t,pt.x,pt.y);
	// }
	// return 1;
	// std::vector<Arc> arcs = creatArcFromcrossLine(Line(p1,p3),Line(p2,p4),1);
	// //arcs.push_back(arc);
	// for(int i=0;i<arcs.size();i++)
	// {
	//   printf("%d: (%.2f %.2f) (%.2f %.2f) (%.2f %.2f)\n",i,arcs[i].center_.x,arcs[i].center_.y,arcs[i].start_.x,arcs[i].start_.y,arcs[i].end_.x,arcs[i].end_.y);
	//  // arc[i] = Arc(arc[i].center_,arc[i].radius_,arc[i].start_yaw_,arc[i].end_yaw_);
	//  // printf("%d: (%.2f %.2f) (%.2f %.2f) (%.2f %.2f)\n",i,arc[i].center_.x,arc[i].center_.y,arc[i].start_.x,arc[i].start_.y,arc[i].end_.x,arc[i].end_.y);
	// }
	//  l1.printfLine();
	// Geolib::Point pt, p1(0,1), p2(1,0);
	// Geolib::Line ltmp = Geolib::getVertical(Geolib::Line(p1,p2),(p1+p2)/2,pt);
	// ltmp.printfLine();
	// printf("%.2f %.2f\n",pt.x,pt.y);
	// return 0;
	// Geolib::getCrossPoint(l1,l2,pt);
	// printf("%.2f %.2f\n",pt.x,pt.y);
	// Geolib::Line l3 = Geolib::verticalOffsetline(l2,1);
	// Geolib::getCrossPoint(l1,l3,pt);
	// printf("%.2f %.2f\n",pt.x,pt.y);
	// l3 = Geolib::verticalOffsetline(l2,-1);
	// Geolib::getCrossPoint(l1,l3,pt);
	// printf("%.2f %.2f\n",pt.x,pt.y);
	// printf("a: %.2f %.2f\n",Geolib::angel_diff(3.1,-3.1),Geolib::angel_diff(0.1,-0.1));
	// Geolib::angel_diff(0.1,-0.1);
	// Geolib::Point start(0,0), p;
	// Geolib::Spiral sp(start,0,1,0.1,0.1);

	// for(double s = 0.0;s<sp.getlength();s+= 0.1 )
	// {
	//   p = sp.valueAt(s);
	//   printf("%.2f %.3f %.3f\n",s,p.x,p.y);
	// }

	// double dt = arc.getdtfromdis(0.05);
	// 		for(double t = 0; t < 1;t+= dt )
	// 		{
	// 			Geolib::Point pt = arc.getPointAt(t);
	// 			double yaw = arc.getYawAt(t);
	//
	// 		}

	return 0;
}
