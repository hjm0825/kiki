#include <geo_lib/spiral.h>

namespace Geolib
{
	Point Spiral::valueAt(double s)
	{
		Point p;
		double x, y, t;
		odrSpiral(s, curvDot_, x, y, t);
		p.x = x;
		p.y = y;
		return p;
	}
}

void addline(geometry_msgs::Point start, geometry_msgs::Point end, std::vector<geometry_msgs::Point> &path)
{
	double res = 0.1;
	double line_length = sqrtf((start.x - end.x) * (start.x - end.x) + (start.y - end.y) * (start.y - end.y));
	if (!line_length)
		return;
	int line_num = int(line_length / res) + 1;
	double dx = (end.x - start.x) / line_num;
	double dy = (end.y - start.y) / line_num;
	for (int i = 0; i < line_num; i++)
	{
		geometry_msgs::Point rpt;
		rpt.x = start.x + i * dx;
		rpt.y = start.y + i * dy;
		path.push_back(rpt);
	}
}
void addarc(geometry_msgs::Point start, geometry_msgs::Point center, double radius, bool followclock, std::vector<geometry_msgs::Point> &path)
{
	double res = 0.1;
	double yaw = atan2(start.y - center.y, start.x - center.x);
	double dth = res / radius;
	for (double theta = 0.0; theta < 1.5708; theta += dth)
	{
		double tx, ty;
		tx = radius * cos(theta);
		ty = radius * sin(theta);

		if (followclock)
			ty *= -1.0;
		geometry_msgs::Point rpt;
		rpt.x = tx * std::cos(yaw) - ty * std::sin(yaw) + center.x;
		rpt.y = tx * std::sin(yaw) + ty * std::cos(yaw) + center.y;
		path.push_back(rpt);
	}
}