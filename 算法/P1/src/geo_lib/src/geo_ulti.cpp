

#include <assert.h>
#include <math.h>
#include <vector>
#include <iostream>
#include <limits>
#include <stddef.h>
#include <stdio.h>
#include <geo_lib/geo_ulti.h>

namespace Geolib
{
    bool doublenumequal(double a, double b)
    {
        if (fabs(a - b) < GEOLIB_FUZZY_EPSILON)
            return true;
        return false;
    }
    // 计算点到线距离（直线为垂直距离，线段为最近点距离）
    double disPoint2Line(Line line, Point pt, Point &closspoint)
    {
        Line vline = getVertical(line, pt, closspoint);

        if (isPointOnline(line, closspoint))
        {
            // printf("1111\n");
            return pt.distance(closspoint);
        }
        else
        {
            return 100000.0;
        }

        if (closspoint.distance(line.start_) > closspoint.distance(line.end_))
        {
            // printf("2222\n");
            closspoint = line.end_;
            return pt.distance(line.end_);
        }
        // printf("3333\n");
        closspoint = line.start_;
        return pt.distance(line.start_);
    }
    // 计算点到弧线距离
    double disPoint2Arc(Arc arc, Point pt, Point &closspoint)
    {
        double dt = arc.getdtfromdis(0.05);
        closspoint = arc.end_;
        double dis = arc.end_.distance(pt);
        for (double t = 0.0; t < 1.0; t += dt)
        {
            Geolib::Point arcp = arc.getPointAt(t);
            if (dis > arcp.distance(pt))
            {
                dis = arcp.distance(pt);
                closspoint = arcp;
            }
        }
        return dis;
    }
    // 判断一个点是否在直线或者线段上
    bool isPointOnline(Line t_line, Point t_point)
    {
        double diff = t_point.x * t_line.a_ + t_point.y * t_line.b_ + t_line.c_;

        if (!t_line.issegment_ && fabs(diff) < GEOLIB_FUZZY_EPSILON)
            return true;
        if (fabs(diff) < GEOLIB_FUZZY_EPSILON)
        {
            if (doublenumequal(t_line.start_.x, t_line.end_.x))
            {
                if (t_point.y >= fmin(t_line.start_.y, t_line.end_.y) && t_point.y <= fmax(t_line.start_.y, t_line.end_.y))
                    return true;
            }
            if (doublenumequal(t_line.start_.y, t_line.end_.y))
            {
                if (t_point.x >= fmin(t_line.start_.x, t_line.end_.x) && t_point.x <= fmax(t_line.start_.x, t_line.end_.x))
                    return true;
            }
            if ((t_point.x >= fmin(t_line.start_.x, t_line.end_.x) && t_point.x <= fmax(t_line.start_.x, t_line.end_.x)) &&
                (t_point.y >= fmin(t_line.start_.y, t_line.end_.y) && t_point.y <= fmax(t_line.start_.y, t_line.end_.y)))
                return true;
        }
        return false;
    }

    // 判断一个点是否在圆弧上
    bool isPointOnArc(Arc t_arc, Point t_point)
    {
        Point center = t_arc.center_;
        double dis = center.distance(t_point);
        if (fabs(dis - fabs(t_arc.radius_)) > 0.0001) // 点在圆外
            return false;
        Arc tmparc(t_arc.center_, t_arc.radius_, t_arc.start_, t_point);
        // printf("len %.2f   len %.2f\n",tmparc.getlength(),t_arc.getlength());
        if (tmparc.getlength() <= t_arc.getlength())
            return true;
        return false;
    }

    // 计算两个直线或者线段的交点，无交点则返回false
    bool getCrossPoint(Line l1, Line l2, Point &crosspoint)
    {
        double mm = l1.a_ * l2.b_ - l2.a_ * l1.b_;
        if (fabs(mm) < GEOLIB_FUZZY_EPSILON)
            return false;
        double tmpx = (l1.b_ * l2.c_ - l2.b_ * l1.c_) / mm;
        double tmpy = (l2.a_ * l1.c_ - l1.a_ * l2.c_) / mm;
        crosspoint.x = tmpx;
        crosspoint.y = tmpy;
        return isPointOnline(l1, crosspoint) && isPointOnline(l2, crosspoint);
    }

    // 过一点做直线的垂线并且计算垂足
    Line getVertical(const Line &line, const Point &pt, Point &crosspoint)
    {
        Line oriline(line);
        oriline.issegment_ = false;
        Line vertical(-line.b_, line.a_, 0);
        if (!line.a_)
        {
            vertical.a_ = line.b_;
            vertical.b_ = 0;
        }
        if (!line.b_)
        {
            vertical.a_ = 0;
            vertical.b_ = line.a_;
        }
        vertical.update_c(pt);
        getCrossPoint(line, vertical, crosspoint);
        return vertical;
    }

    // 计算线段的垂直平分线1
    bool getSegmentVertical(const Line &line, Line &verticalline)
    {
        if (!line.issegment_)
            return false;
        Point pt;
        verticalline = getVertical(line, (line.start_ + line.end_) / 2, pt);
        return true;
    }
    // 计算线段的垂直平分线2
    bool getSegmentVertical(const Point &ps, const Point &pe, Line &verticalline)
    {
        if (ps.fuzzyEquals(pe))
            return false;
        Line l(ps, pe);
        return getSegmentVertical(l, verticalline);
    }

    // 计算两条直线的角平分线
    bool getAngularBisector(const Line &l1, const Line &l2, Line &lres)
    {
        Line nl1(l1), nl2(l2);
        nl1.issegment_ = false;
        nl2.issegment_ = false;
        Point pt;
        if (!getCrossPoint(nl1, nl2, pt))
        {
            return false;
        }
        double dis = pt.distance(l1.start_);
        Point dp1 = (l1.start_ - pt);
        dp1.normalize();
        Point dp2 = (l2.start_ - pt);
        dp2.normalize();
        return getSegmentVertical(pt + dp1, pt + dp2, lres);
    }
    // 直线偏移
    Line offsetline(const Line &line, double dx, double dy)
    {
        Line offline(line);
        if (offline.issegment_)
        {
            offline.start_.translate(dx, dy);
            offline.end_.translate(dx, dy);
            offline.update_c(offline.start_);
        }
        else
        {
            Point pt = offline.getPointAt(0);
            pt.translate(dx, dy);
            offline.update_c(pt);
        }
        return offline;
    }

    // 直线沿垂线方向平移 平移量dis，左正右负
    Line verticalOffsetline(const Line &line, double dis)
    {
        double dx = 0, dy = 0;
        Line offline(line);
        if (offline.issegment_)
        {
            double directyaw = atan2(offline.end_.y - offline.start_.y, offline.end_.x - offline.start_.x);
            double offsetyaw = directyaw + M_PI * 0.5;
            if (dis < 0)
                offsetyaw = directyaw - M_PI * 0.5;
            dx = fabs(dis) * cos(offsetyaw);
            dy = fabs(dis) * sin(offsetyaw);
            return offsetline(offline, dx, dy);
        }
        if (!line.a_)
        {
            dy = dis;
            return offsetline(offline, dx, dy);
        }
        if (!line.b_)
        {
            dx = dis;
            return offsetline(offline, dx, dy);
        }

        Point dp = Point(offline.a_, offline.b_);
        dp.normalize();
        dp = dp * dis;

        dx = dp.x;
        dy = dp.y;

        return offsetline(offline, dx, dy);
    }

    // 圆弧沿着圆心方向缩放平移,平移量dis，左正右负
    Arc verticalOffsetArc(const Arc &arc, double dis)
    {
        double r = arc.radius_;
        double direct = 1.0;
        if (r > 0) // 逆时针
        {
            if (dis > 0)
                direct = -1.0;
        }
        if (r < 0)
        {
            if (dis < 0)
                direct = -1.0;
        }
        r = fabs(r) + direct * fabs(dis);
        if (r <= 0)
            return arc;
        return Arc(arc.center_, r * fabs(arc.radius_) / arc.radius_, arc.start_yaw_, arc.end_yaw_);
    }
    // 圆上三点生成圆弧
    bool greatArcFrom3Point_a(Point start, Point mid, Point end, Arc &arc, bool iscircle)
    {
        if (start.fuzzyEquals(mid) || start.fuzzyEquals(end) || mid.fuzzyEquals(end))
            return false;
        Line l1, l2;
        Point pt;
        if (!getSegmentVertical(start, mid, l1) || !getSegmentVertical(end, mid, l2))
            return false;
        if (!getCrossPoint(l1, l2, pt))
            return false;
        double r = (pt.distance(start) + pt.distance(mid) + pt.distance(end)) / 3;
        // arc.center_ = pt;
        // arc.radius_ = r;
        arc = Arc(pt, r, start, end, iscircle);

        return true;
    }

    // 计算与相交两线相切的圆弧组（给定两条线和半径）
    std::vector<Arc> creatArcFromcrossLine(const Line &line1, const Line &line2, double radius)
    {
        std::vector<Arc> arcs;
        std::vector<Line> lines;
        std::vector<Point> points;
        Point crosspoint;
        Line l1(line1), l2(line2);
        l1.issegment_ = false;
        l2.issegment_ = false;
        if (!getCrossPoint(l1, l2, crosspoint) || !radius)
            return arcs;
        lines.push_back(verticalOffsetline(l1, radius));
        lines.push_back(verticalOffsetline(l1, -radius));
        lines.push_back(verticalOffsetline(l2, radius));
        lines.push_back(verticalOffsetline(l2, -radius));

        if (getCrossPoint(lines[0], lines[2], crosspoint))
            points.push_back(crosspoint);
        // printf("%.2f %.2f\n",crosspoint.x,crosspoint.y);
        if (getCrossPoint(lines[0], lines[3], crosspoint))
            points.push_back(crosspoint);
        if (getCrossPoint(lines[1], lines[2], crosspoint))
            points.push_back(crosspoint);
        if (getCrossPoint(lines[1], lines[3], crosspoint))
            points.push_back(crosspoint);

        for (int i = 0; i < points.size(); i++)
        {
            // printf("%.2f %.2f\n",points[i].x,points[i].y);
            Point vp1, vp2;
            getVertical(l1, points[i], vp1);
            getVertical(l2, points[i], vp2);
            arcs.push_back(Arc(points[i], radius, vp1, vp2));
        }

        return arcs;
    }

    // 判断点在有向直线的哪一侧,左侧为1，右侧为-1
    int lineSideOfPoint(Point start, Point end, Point pt)
    {
        double check_num = (start.x - pt.x) * (end.y - pt.y) - (start.y - pt.y) * (end.x - pt.x);
        if (check_num < 0)
            return -1; // right
        else if (check_num > 0)
            return 1; // left
        else
            return 0; // on the line
    }

    // 计算与相交两线相切的圆弧（给定四个点和半径）
    bool creatArcFromcrossLine(Point s1, Point e1, Point s2, Point e2, double radius, Arc &arc)
    {
        if (s1.fuzzyEquals(e1) || s2.fuzzyEquals(e2))
            return false;
        Line l1 = Line(s1, e1, false);
        Line l2 = Line(s2, e2, false);
        Point pt;
        // printf("crosspoint:(%.2f %.2f)\n",pt.x,pt.y);
        if (getCrossPoint(l1, l2, pt))
        {
            return creatArcFromcrossLine(s1, pt, s2, radius, arc);
        }
        return false;
    }
    // 计算与相交两线相切的圆弧（给定三个点和半径）
    bool creatArcFromcrossLine(Point start, Point mid, Point end, double radius, Arc &arc)
    {
        if (start.fuzzyEquals(mid) || start.fuzzyEquals(end) || mid.fuzzyEquals(end))
        {
            return false;
        }
        Point va = start - mid;
        Point vb = end - mid;
        double cosangle = va.dot(vb) / (va.length() * vb.length());
        double angle = acos(cosangle);
        double movedis = radius / tan(angle * 0.5);
        if (movedis > va.length() * 0.5 || movedis > vb.length() * 0.5)
        {
            // printf("va or vb distance too short\n");
            return false;
        }
        va.normalize();
        vb.normalize();
        Point foota = mid + va * movedis;
        Point footb = mid + vb * movedis;
        Line la, lb;
        Point pt;
        la = getVertical(Line(mid, start), foota, pt);
        lb = getVertical(Line(mid, end), footb, pt);
        if (!getCrossPoint(la, lb, pt))
        {
            // printf("no crosspoint\n");
            return false;
        }
        arc = Arc(pt, radius, foota, footb);
        // printf("arc.getlength() : %.2f\n",arc.getlength());
        if (arc.getlength() > radius * M_PI)
            arc = Arc(pt, -radius, foota, footb);
        // printf("angle  %.2f, movedis: %.2f\n",angle, movedis);
        return true;
    }

    // 判断一个点是否在闭合多边形内
    // polygon:顺序存储多边形的点，多边形第一个点重复录入
    bool isInPolygonClose(Point pt, std::vector<Point> polygon)
    {
        if (polygon.empty())
            return false;
        polygon.pop_back();
        return isInPolygon(pt, polygon);
    }

    // 判断一个点是否在闭合多边形内
    // polygon:顺序存储多边形的点，数组size即为多边形定点个数
    bool isInPolygon(Point pt, std::vector<Point> polygon)
    {
        if (polygon.empty())
            return false;
        int ncount = polygon.size();
        if (ncount < 2)
            return false;
        if (ncount == 2)
            return isPointOnline(Line(polygon[0], polygon[1]), pt);
        int ncross = 0;
        for (int i = 0; i < ncount; i++)
        {
            Point p1 = polygon[i];
            Point p2 = polygon[(i + 1) % ncount]; // 相邻两条边p1,p2
            // printf("(%.2f %.2f)  (%.2f %.2f)",p1.x,p1.y,p2.x,p2.y);
            if (p1.y == p2.y)
                continue;
            if (isPointOnline(Line(p1, p2), pt))
                return true; // 点在多边形一条边上
            if (pt.y < p1.y && pt.y < p2.y)
                continue;
            if (pt.y >= p1.y && pt.y >= p2.y)
                continue;
            double x = (pt.y - p1.y) * (p2.x - p1.x) / (p2.y - p1.y) + p1.x;
            if (x > pt.x)
                ncross++; // 只统计单边交点
        }
        return (ncross % 2 == 1);
    }

    // 多边形扩大或缩小
    // polygon:顺序存储多边形的点，多边形第一个点重复录入
    std::vector<Polygon> zoomPolygonClose(std::vector<Point> polygon, double offset)
    {
        std::vector<Polygon> newpolygon;
        if (polygon.size() < 4)
            return newpolygon;
        polygon.pop_back();
        newpolygon = zoomPolygon(polygon, offset);
        for (int i = 0; i < newpolygon.size(); i++)
        {
            newpolygon[i].push_back(newpolygon[i][0]);
        }
        // if(!newpolygon.empty())
        // {
        //     newpolygon.push_back(newpolygon[0]);
        // }
        return newpolygon;
    }

    // 多边形扩大或缩小
    // polygon:顺序存储多边形的点，数组size即为多边形定点个数
    std::vector<Polygon> zoomPolygon(std::vector<Point> polygon, double offset)
    {

        // 参考CGAL接口,顶点需要逆时针有序存储
        std::vector<Polygon> newpolygon;
        return newpolygon;
    }

    // 三次贝塞尔曲线
    float bezier3funcX(float uu, Point *controlP)
    {
        float part0 = controlP[0].x * uu * uu * uu;
        float part1 = 3 * controlP[1].x * uu * uu * (1 - uu);
        float part2 = 3 * controlP[2].x * uu * (1 - uu) * (1 - uu);
        float part3 = controlP[3].x * (1 - uu) * (1 - uu) * (1 - uu);
        return part0 + part1 + part2 + part3;
    }
    float bezier3funcY(float uu, Point *controlP)
    {
        float part0 = controlP[0].y * uu * uu * uu;
        float part1 = 3 * controlP[1].y * uu * uu * (1 - uu);
        float part2 = 3 * controlP[2].y * uu * (1 - uu) * (1 - uu);
        float part3 = controlP[3].y * (1 - uu) * (1 - uu) * (1 - uu);
        return part0 + part1 + part2 + part3;
    }
    Point bezier3fun(double t, Point *controlP)
    {
        Point pt(0, 0);
        pt = pt + controlP[0] * (1 - t) * (1 - t) * (1 - t);
        pt = pt + controlP[1] * (1 - t) * (1 - t) * 3 * t;
        pt = pt + controlP[2] * (1 - t) * 3 * t * t;
        pt = pt + controlP[3] * t * t * t;
        return pt;
    }
    Point bezier3fun(double t, std::vector<Point> controlP)
    {
        if (t < 0)
            t = 0;
        if (t > 1)
            t = 1;
        Point pt(0, 0);
        pt = pt + controlP[0] * (1 - t) * (1 - t) * (1 - t);
        pt = pt + controlP[1] * (1 - t) * (1 - t) * 3 * t;
        pt = pt + controlP[2] * (1 - t) * 3 * t * t;
        pt = pt + controlP[3] * t * t * t;
        return pt;
    }
    Point bezier2fun(double t, Point *controlP)
    {
        Point pt(0, 0);
        pt = pt + controlP[0] * (1 - t) * (1 - t);
        pt = pt + controlP[1] * (1 - t) * 2 * t;
        pt = pt + controlP[2] * t * t;
        return pt;
    }
    std::vector<Point> bezierInterploation(std::vector<Point> controlpoints, double step_length)
    {
        int originCount = controlpoints.size();
        std::vector<Point> curvePoint;
        if (originCount != 4)
            return curvePoint;
        for (int j = 0; j < 100; j++)
        {
            double u = 0.01 * j;
            curvePoint.push_back(bezier3fun(u, controlpoints));
        }
        return curvePoint;
    }

    // 简单bezier平滑线段交点
    // controlpoints,第一个点和最后一个点为引导点，生成曲线从第二个点到倒数第二个点并且经过其中的控制点
    std::vector<Point> beziersimplesmooth(std::vector<Point> controlpoints, double step_length)
    {
        std::vector<Point> curve;
        double curve_scale = 1.0;
        if (controlpoints.size() < 3)
        {
            return controlpoints;
        }
        int n = controlpoints.size();
        // 增加头尾辅助控制点
        Point tp = controlpoints[0] - controlpoints[1];
        Point tp2 = controlpoints[2] - controlpoints[1];
        Point pstart = controlpoints[1] + tp / tp.length() * tp2.length();
        tp = controlpoints[n - 1] - controlpoints[n - 2];
        tp2 = controlpoints[n - 3] - controlpoints[n - 2];
        Point pend = controlpoints[n - 2] + tp / tp.length() * tp2.length();

        controlpoints[0] = pstart;
        controlpoints[n - 1] = pend;
        std::vector<Point> curvegroups;
        // curvegroups.push_back(pstart);
        // curvegroups.push_back(controlpoints[1]);
        for (int i = 1; i < n - 1; i++)
        {
            Point pc0, pc1, pc2, m1, m2, m3, mc1, mc2;
            pc0 = controlpoints[i - 1];
            pc1 = controlpoints[i];
            pc2 = controlpoints[i + 1];

            m1 = (pc0 + pc1) / 2;
            m2 = (pc1 + pc2) / 2;
            m3 = (m1 + m2) / 2;
            Point trans = pc1 - m3;
            mc1 = m1 + trans;
            mc2 = m2 + trans;
            if (i == 1)
            {
                curvegroups.push_back(pc1);
                Point pv;
                getVertical(Line(pstart, pc1), mc2, pv);
                curvegroups.push_back(pv);
                continue;
            }
            if (i == n - 2)
            {
                // curvegroups.push_back(mc1);
                Point pv;
                getVertical(Line(pend, pc1), mc1, pv);
                curvegroups.push_back(pv);
                curvegroups.push_back(pc1);
                continue;
            }
            curvegroups.push_back(mc1);
            curvegroups.push_back(pc1);
            curvegroups.push_back(pc1);
            curvegroups.push_back(mc2);
        }
        // curvegroups.push_back(controlpoints[n-2]);
        // curvegroups.push_back(pend);
        for (int i = 0; i < curvegroups.size(); i += 4)
        {
            std::vector<Point> beziercurve;
            beziercurve.push_back(curvegroups[i]);
            beziercurve.push_back(curvegroups[i + 1]);
            beziercurve.push_back(curvegroups[i + 2]);
            beziercurve.push_back(curvegroups[i + 3]);

            Point pflag = curvegroups[i];
            for (double t = 0; t <= 1; t += 0.001)
            {
                Point disp = bezier3fun(t, beziercurve);
                if (pflag.distance(disp) >= step_length)
                {
                    curve.push_back(disp);
                    pflag = disp;
                }
            }
        }

        return curve;
    }
    // bezier平滑线段交点
    std::vector<Point> beziersmooth(std::vector<Point> controlpoints, double smooth_dis, double step_length)
    {
        std::vector<Point> curve;
        double curve_scale = 1.0;
        if (controlpoints.size() < 3)
        {
            return controlpoints;
        }
        int n = controlpoints.size();
        // 增加头尾辅助控制点
        double factor = std::min(0.5, smooth_dis / controlpoints[0].distance(controlpoints[1]));
        Point headcontrol = controlpoints[0] + (controlpoints[1] - controlpoints[0]) * factor;
        factor = std::min(0.5, smooth_dis / controlpoints[n - 1].distance(controlpoints[n - 2]));
        Point endcontrol = controlpoints[n - 1] + (controlpoints[n - 2] - controlpoints[n - 1]) * factor;
        Point start = controlpoints[0];
        Point control1 = headcontrol;
        Point control[4];
        for (int i = 1; i < n - 1; i++)
        {
            Point end = controlpoints[i];
            factor = std::min(0.5, smooth_dis / end.distance(start));
            Point newp0 = end + (start - end) * factor;
            factor = std::min(0.5, smooth_dis / end.distance(controlpoints[i + 1]));
            Point newp2 = end + (controlpoints[i + 1] - end) * factor;
            Point trans = end - (newp0 + newp2) / 2;
            double tmppathscale = end.distance(start) / end.distance(controlpoints[i + 1]);
            if (tmppathscale > 2 || tmppathscale < 0.5)
            {
                Point crosspoint;
                getVertical(Line(newp0, newp2), end, crosspoint);
                trans = end - crosspoint;
            }
            Point control2 = newp0 + trans;
            control[0] = start;
            control[1] = control1;
            control[2] = control2;
            control[3] = end;
            start = end;
            control1 = newp2 + trans;
            if (controlpoints[i].distance(controlpoints[i - 1]) < 0.15)
            {
                curve.push_back(controlpoints[i]);
                continue;
            }
            if (controlpoints[i].distance(controlpoints[i + 1]) < 0.15)
            {
                curve.push_back(controlpoints[i]);
                continue;
            }
            // printf("%d (%.2f %.2f)(%.2f %.2f)(%.2f %.2f)(%.2f %.2f)\n",i,start.x,start.y,control1.x,control1.y,control2.x,control2.y,end.x,end.y);
            for (int j = 0; j < 100; j++)
            {
                double u = 0.01 * j;
                curve.push_back(bezier3fun(u, control));
            }
        }
        control[0] = start;
        control[1] = control1;
        control[2] = endcontrol;
        control[3] = controlpoints[n - 1];
        for (int j = 0; j < 100; j++)
        {
            double u = 0.01 * j;
            curve.push_back(bezier3fun(u, control));
        }
        return curve;
    }
    // bezier平滑线段交点
    std::vector<Point> beziersmooth(Point p0, Point p1, Point p2, double smooth_dis, double step_length)
    {
        std::vector<Point> curve;
        double curve_scale = 1.0;
        double factor = std::min(0.5, smooth_dis / p0.distance(p1));
        printf("%.2f  %.2f factor %.2f\n", smooth_dis, p0.distance(p1), factor);
        Point newp0 = p1 + (p0 - p1) * factor;
        factor = std::min(0.5, smooth_dis / p1.distance(p2));
        Point newp2 = p1 + (p2 - p1) * factor;
        p0 = newp0;
        p2 = newp2;
        Point mp1 = (p0 + p1) / 2;
        Point mp2 = (p1 + p2) / 2;
        Point trans = p1 - (mp1 + mp2) / 2;
        mp1 = mp1 + trans;
        mp2 = mp2 + trans;
        printf("mp1:(%.2f %.2f)  mp2:(%.2f %.2f)\n", mp1.x, mp1.y, mp2.x, mp2.y);
        Point control[3];
        control[0] = p0;
        control[1] = mp1;
        control[2] = p1;
        for (int i = 0; i < 100; i++)
        {
            double u = 0.01 * i;

            curve.push_back(bezier2fun(u, control));
        }
        control[0] = p1;
        control[1] = mp2;
        control[2] = p2;
        for (int i = 0; i < 100; i++)
        {
            double u = 0.01 * i;

            curve.push_back(bezier2fun(u, control));
        }
        return curve;
    }

    int factorial(int n)
    {
        long int res = 1;
        for (int i = 1; i <= 2 * n; ++i)
        {
            res *= i;
        }
        return res;
    }
    // 螺旋线辅助函数
    Point clothoidcooridnate(double A, double distance)
    {
        Point res;
        double x = 0.0;
        double y = 0.0;
        for (int n = 0; n < 20; n++)
        {
            long int factorial = 1;
            for (int i = 1; i <= 2 * n; ++i)
            {
                factorial *= i;
            }
            x += pow(-1, n) * pow(A, 2 * n) * pow(distance, 4 * n + 1) /
                 (double(factorial) * (4 * n + 1) * pow(2, 2 * n));
            y += pow(-1, n) * pow(A, 2 * n + 1) * pow(distance, 4 * n + 3) /
                 (double(factorial) * (2 * n + 1) * (4 * n + 3) * pow(2, 2 * n + 1));
            //  if(n == 10)
            //  cout << A<<"   "<<distance<<endl;
            if (fabs(x) + fabs(y) > 100000000000000.0) // 在半径过小时会出现数字超过double界限//螺旋线发散
            {
                x = 1.1111;
                y = 0;
                break;
            }
        }
        res.x = x;
        res.y = y;
        return res;
    }

    // 螺旋线计算函数
    // 给定曲率变化率，计算不同距离的坐标点和方位角
    Point clothoid(double curveStart, double rate, double distance)
    {
        double A = rate; //(curveEnd - curveStart) / curveLength;
        double s0 = curveStart / A;
        double x1, y1, x2, y2;
        Point res, p1, p2;
        p1 = clothoidcooridnate(A, s0);
        double heading1 = A / 2 * s0 * s0;
        p2 = clothoidcooridnate(A, s0 + distance);
        // cout << p2[0] <<"   "<<p2[1]<<"  "<<p2[0]-p1[0]<<endl;
        // cout << A <<"   "<<curveStart<<"  "<<heading1<<endl;
        res.x = cos(heading1) * (p2.x - p1.x) + sin(heading1) * (p2.y - p1.y);
        res.y = -sin(heading1) * (p2.x - p1.x) + cos(heading1) * (p2.y - p1.y);
        res.th = A / 2 * distance * distance + curveStart * distance;
        return res;
    }

    // 螺旋线计算函数
    // 默认曲率从0开始，给定终点曲率，根据曲线长度的变化生成不同弯曲程度的曲线，输出终点坐标以及方位角
    Point clothoid(double curveEnd, double curveLength)
    {
        double A = curveEnd / curveLength; //(curveEnd - curveStart) / curveLength;
        Point res, p2;
        p2 = clothoidcooridnate(A, curveLength);
        // printf("p2: %.2f %.2f \n",p2.x,p2.y);
        res.x = p2.x;
        res.y = p2.y;
        res.th = A / 2 * curveLength * curveLength;
        return res;
    }
    std::vector<Point> interline(Point start, Point end, double step)
    {
        double yaw = (end - start).angle();
        std::vector<Point> res;
        int index = (end - start).length() / step + 1;
        Point dp = end - start;
        dp.normalize();
        start.th = yaw;
        for (int i = 0; i < index; i++)
        {
            Point pt = start + dp * i * step;
            res.push_back(start + dp * i * step);
        }
        return res;
    }
    // 综合平滑函数//通用模型
    // controls中包含四个点，必须前两个点为一组，后两个一组,前两个为起始边(如果有顺序)
    std::vector<Point> comcurvefun(double minradius, std::vector<Point> controls, std::vector<Point> markpoints)
    {
        std::vector<Point> res;
        if (controls.size() != 4)
        {
            return res;
        }
        Point p0, p1, p2, p3;
        Line linemid;
        getAngularBisector(Line(controls[0], controls[1]), Line(controls[2], controls[3]), linemid);
        Line nl1(controls[0], controls[1], false), nl2(controls[2], controls[3], false);
        Point pt;
        if (!getCrossPoint(nl1, nl2, pt))
        {
            return res;
        }
        double dis0 = pt.distance(controls[0]);
        double dis1 = pt.distance(controls[1]);
        double dis2 = pt.distance(controls[2]);
        double dis3 = pt.distance(controls[3]);
        double disfinal = std::min(std::min(dis0, dis1), std::min(dis2, dis3));
        // dis2 = std::min(dis2, dis3);
        bool isturn = false;
        Point pstart = pt + (controls[0] - pt) / (controls[0] - pt).length() * disfinal;
        Point pend = pt + (controls[2] - pt) / (controls[2] - pt).length() * disfinal;
        p1 = (pstart + pend) / 2;
        p0 = pt;
        // printf("line %d\n",lineSideOfPoint(p1, p0, pstart));
        if (lineSideOfPoint(p1, p0, pstart) == -1) // 起点在角平分线右侧，满足标准三角形模型
        {
            p2 = pstart;
        }
        else // 需要反转轨迹，朝向增加pi
        {
            isturn = true;
            p2 = pend;
        }
        std::vector<Point> endpoints, startpoints;
        if (!isPointOnline(Line(controls[0], controls[1]), pstart)) // 起点需要延长
        {
            // printf("延长起点\n");
            Point tps = controls[0];
            if (dis1 < dis0)
                tps = controls[1];
            startpoints = interline(tps, pstart, 0.05);
        }
        // else//起点需要延长
        if (!isPointOnline(Line(controls[2], controls[3]), pend)) // 终点需要延长
        {
            // printf("延长终点\n");
            Point tpe = controls[2];
            if (dis3 < dis2)
                tpe = controls[3];
            endpoints = interline(pend, tpe, 0.05);
        }

        std::vector<Point> midpoints = curvefun(minradius, p0, p1, p2, markpoints);
        for (int i = 0; i < startpoints.size(); i++)
        {
            res.push_back(startpoints[i]);
        }
        if (isturn)
        {
            for (int i = 0; i < midpoints.size(); i++)
            {
                Point pt2 = midpoints[midpoints.size() - 1 - i];
                pt2.th += M_PI;
                res.push_back(pt2);
            }
        }
        else
        {
            for (int i = 0; i < midpoints.size(); i++)
            {
                res.push_back(midpoints[i]);
            }
        }

        for (int i = 0; i < endpoints.size(); i++)
        {
            res.push_back(endpoints[i]);
        }
        return res;
    }

    // 计算vector方差
    double variance(std::vector<double> resultSet)
    {
        double sum = 0;
        int n = resultSet.size();
        for (int i = 0; i < n; i++)
        {
            sum += resultSet[i];
        }
        double mean = sum / n;
        if (fabs(mean) > 0.2)
            return 100;
        sum = 0;
        for (int i = 0; i < n; i++)
        {
            sum += (resultSet[i] - mean) * (resultSet[i] - mean);
        }
        return sum / (n - 1);
    }
    // 综合平滑函数//标准三角形模型
    std::vector<Point> curvefun(double minradius, Point p0, Point p1, Point p2, std::vector<Point> markpoints)
    {
        double transform_yaw = (p2 - p1).angle();
        Point transform_xy = p1;
        for (int i = 0, n = markpoints.size(); i < n; i++) // 将拟合点转换到标准坐标系下，先平移，后旋转，和最后恢复坐标的顺序相反
        {
            markpoints[i].x -= transform_xy.x;
            markpoints[i].y -= transform_xy.y;
            double tx = cos(-transform_yaw) * markpoints[i].x - sin(-transform_yaw) * markpoints[i].y;
            double ty = sin(-transform_yaw) * markpoints[i].x + cos(-transform_yaw) * markpoints[i].y;
            markpoints[i].x = tx;
            markpoints[i].y = ty;
        }
        Point pc(0, 0);
        Point px((p2 - p1).length(), 0);
        Point py(0, (p0 - p1).length());
        Line yline(pc, py, false);
        double dyaw = (py - px).angle();
        double curveend, curverate;
        double mindis = 10000000.0, bestlen = 0, bestrate = 1;
        Point bestcenter;
        for (double radius = minradius; radius <= 100.0; radius += 0.1)
        {
            curveend = 1 / radius;
            for (double dis = 0.05; dis < 3 * px.x; dis += 0.1)
            {
                Point cpt = clothoid(curveend, dis); // 此处得到标准螺旋线，需要进行坐标转换
                if (cpt.x == 1.1111)
                {
                    printf("goterror!\n");
                    break;
                }
                // printf("tmp: %.2f %.2f  dis:%.2f\n",cpt.x,cpt.y,dis);
                cpt.rotate(dyaw);
                cpt.translate(px);
                if (cpt.x < 0 || cpt.th > 3.14)
                {
                    break;
                }
                Point tmpp(sin(cpt.th), -cos(cpt.th));
                // printf("tmp: %.2f %.2f %.2f %.2f\n",tmpp.x,tmpp.y,cpt.x,cpt.y);
                tmpp = tmpp + cpt;
                Line lcenter(tmpp, cpt, false);
                Point center;
                getCrossPoint(lcenter, yline, center); // 过螺旋线终点，垂直于其朝向的直线与y轴交点即为圆心
                double realR = (center - cpt).length();
                std::vector<double> data;
                for (int i = 0; i < markpoints.size(); i++)
                {
                    data.push_back((center - markpoints[i]).length() - realR);
                    // tmpdis += fabs((center - markpoints[i]).length() - radius);
                }
                double tmpdis = variance(data);
                // fprintf(fp,"radius: %.3f  dis: %.3f  tmpdis: %.3f\n",radius,dis,tmpdis);
                if (mindis > tmpdis)
                {
                    mindis = tmpdis;
                    bestlen = dis;
                    bestcenter = center;
                    bestrate = curveend / dis;
                    // bestrate = 1/dis/realR;
                    // printf("R: %.4f\n",R);
                }
            }
        }
        // fclose(fp);
        printf("bestrate: %.4f bestlen: %.4f bestR:%.3f\n", bestrate, bestlen, 1 / bestrate / bestlen);
        std::vector<Point> res, restmp;
        for (double dis = 0; dis <= bestlen; dis += 0.05)
        {
            Point cpt = clothoid(0, bestrate, dis);
            // printf("tmp point: %.2f %.2f\n",cpt.x,cpt.y);
            cpt.rotate(dyaw);
            cpt.translate(px);
            res.push_back(cpt);
            cpt.x *= -1.0;
            cpt.th *= -1.0;
            restmp.push_back(cpt);
        }
        printf("px: %.4f py: %.4f\n", px.x, py.y);
        printf("bestcenter:(%.4f, %.4f), clothiodend:(%.4f %.4f)\n", bestcenter.x, bestcenter.y, res[res.size() - 1].x, res[res.size() - 1].y);
        double circleyaw = (res[res.size() - 1] - bestcenter).angle();
        double realr = (bestcenter - res[res.size() - 1]).length();
        double circlestep = 0.05 / realr;
        printf("realr: %.2f   circleyaw:%.2f\n", realr, circleyaw);

        //
        // res.clear();
        //
        for (double an = circleyaw; an < M_PI - circleyaw; an += circlestep)
        {
            Point newp(realr * cos(an), realr * sin(an), an + M_PI / 2);
            // printf("arc point: %.2f %.2f\n",newp.x,newp.y);
            res.push_back(newp + bestcenter);
        }
        printf("curve length: c1: %.2f  c2: %.2f c3: %.2f\n", bestlen, (M_PI / 2 - circleyaw) * realr, bestlen);
        printf("curve length: c1: %lu  c2: %lu c3: %lu\n", restmp.size(), res.size() - restmp.size(), restmp.size());
        for (int i = 0, n = restmp.size(); i < n; i++)
        {
            res.push_back(restmp[n - i - 1]);
        }
        // 恢复初始坐标系
        printf("trans: (%.2f %.2f) yaw: %.2f\n", transform_xy.x, transform_xy.y, transform_yaw);
        for (int i = 0, n = res.size(); i < n; i++)
        {
            double tx = cos(transform_yaw) * res[i].x - sin(transform_yaw) * res[i].y;
            double ty = sin(transform_yaw) * res[i].x + cos(transform_yaw) * res[i].y;
            res[i].x = tx + transform_xy.x;
            res[i].y = ty + transform_xy.y;
            res[i].th += transform_yaw;
        }
        return res;
    }
    // 综合平滑函数//标准四点角平分线模型
    // std::vector<Point> curvefun(Point p0, Point p1, Point p2, Point p3, std::vector<Point> markpoints)
    // {
    // }

    // 计算圆弧和直线的交点
    std::vector<Point> getLineCrossArc(Line line, Arc arc)
    {
        if (line.issegment_)
            return getSeglineCrossArc(line, arc);
        std::vector<Point> tmppoints, crosspoints;
        Point center = arc.center_;
        Point pt;
        getVertical(line, center, pt);
        double dis = center.distance(pt);
        printf("dis: %.3f\n", dis);
        if (fabs(dis - fabs(arc.radius_)) < 0.0001) // 点在圆上
        {
            tmppoints.push_back(pt);
        }
        else if (dis < fabs(arc.radius_)) // 点在圆内
        {
            Point direct;
            double factor;
            if (pt.fuzzyEquals(center)) // 经过圆心
            {
                direct = line.getDirection();
                factor = fabs(arc.radius_);
                direct.normalize();
                direct = direct * factor;
                tmppoints.push_back(center + direct);
                tmppoints.push_back(center - direct);
            }
            else
            {
                factor = sqrt(arc.radius_ * arc.radius_ - dis * dis);
                direct = line.getDirection();
                direct.normalize();
                direct = direct * factor;
                tmppoints.push_back(pt + direct);
                tmppoints.push_back(pt - direct);
                // direct.rotate(M_PI*0.5);
            }
        }
        else
        {
            return tmppoints;
        }
        for (int i = 0; i < tmppoints.size(); i++)
        {
            // printf("#%d  %.2f  %.2f\n",i,tmppoints[i].x,tmppoints[i].y);
            if (isPointOnArc(arc, tmppoints[i]))
                crosspoints.push_back(tmppoints[i]);
        }
        return crosspoints;
    }

    // 计算圆弧和线段的交点
    std::vector<Point> getSeglineCrossArc(Line Segline, Arc arc)
    {
        if (!Segline.issegment_)
            return getLineCrossArc(Segline, arc);
        Line tmpline(Segline);
        tmpline.issegment_ = false;
        std::vector<Point> tmppoints, crosspoints;
        tmppoints = getLineCrossArc(tmpline, arc);
        // printf("ddddd %d\n",tmppoints.size());
        for (int i = 0; i < tmppoints.size(); i++)
        {
            if (isPointOnline(Segline, tmppoints[i]))
                crosspoints.push_back(tmppoints[i]);
        }
        return crosspoints;
    }

}
