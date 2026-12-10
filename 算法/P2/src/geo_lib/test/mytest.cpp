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



#include <geo_lib/geo_ulti.h>


// The >> operator disappeared in yaml-cpp 0.5, so this function is
// added to provide support for code written under the yaml-cpp 0.3 API.
using namespace Geolib;

double fitpi(double yaw)
{
	while(yaw >= M_PI) yaw -= 2*M_PI;
	while(yaw < - M_PI) yaw += 2*M_PI;
	return yaw;
}
int main(int argc, char **argv)
{
	//计算点到线距离（直线为垂直距离，线段为最近点距离）
    //double disPoint2Line(Line line, Point pt, Point& closspoint);
	// Point pt;
	// Line line(Point(0.0,0.0),Point(2.0,2.0));
	// double dis = disPoint2Line(line,Point(1.0,0.0),pt);
	// printf("dis:%.2f",dis);

	//计算点到弧线距离
    //double disPoint2Arc(Arc arc, Point pt, Point& closspoint);
	Arc arc(Point(0,0),1,0.7,4.0);
	Point pt;
	double dis = disPoint2Arc(arc,Point(1.0,0.0),pt);
	printf("dis:%.2f",dis);

	return 1;
}


