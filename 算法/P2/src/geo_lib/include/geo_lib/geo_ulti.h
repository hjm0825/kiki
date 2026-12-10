/* Copyright Â© 2018 Ã˜ystein Myrmo (oystein.myrmo@gmail.com)
 *
 * Permission is hereby granted, free of charge, to any person obtaining a copy
 * of this software and associated documentation files (the "Software"), to deal
 * in the Software without restriction, including without limitation the rights
 * to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
 * copies of the Software, and to permit persons to whom the Software is
 * furnished to do so, subject to the following conditions:
 *
 * The above copyright notice and this permission notice shall be included in all
 * copies or substantial portions of the Software.
 *
 * THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
 * IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
 * FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
 * AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
 * LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
 * OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
 * SOFTWARE.
 */
#ifndef GEO_LIB_ULTI_H
#define GEO_LIB_ULTI_H

#include <assert.h>
#include <math.h>
#include <vector>
#include <limits>
#include <stddef.h>
#include <stdio.h>
// #include <geo_lib/spiral.h>
#include <geo_lib/Arc.h>
#include <geo_lib/Line.h>
#include <geo_lib/Curve.h>
// #include <geo_lib/Cubic_spline.h>

#define GEOLIB_FUZZY_EPSILON 0.0001
#define GEOLIB_DEFAULT_INTERVALS 10
#define GEOLIB_DEFAULT_MAX_ITERATIONS 15

typedef std::vector<Geolib::Point> Polygon;

namespace Geolib
{

    // 计算点到线距离（直线为垂直距离，线段为最近点距离）
    double disPoint2Line(Line line, Point pt, Point &closspoint);

    // 计算点到弧线距离
    double disPoint2Arc(Arc arc, Point pt, Point &closspoint);

    // 判断一个点是否在直线或者线段上
    bool isPointOnline(Line t_line, Point t_point);

    // 判断一个点是否在圆弧上
    bool isPointOnArc(Arc t_arc, Point t_point);

    // 计算两个直线或者线段的交点，无交点则返回false
    bool getCrossPoint(Line l1, Line l2, Point &crosspoint);

    // 过一点做直线的垂线并且计算垂足
    Line getVertical(const Line &line, const Point &pt, Point &crosspoint);

    // 计算线段的垂直平分线1
    bool getSegmentVertical(const Line &line, Line &verticalline);

    // 计算线段的垂直平分线2
    bool getSegmentVertical(const Point &ps, const Point &pe, Line &verticalline);

    // 计算两条直线的角平分线
    bool getAngularBisector(const Line &l1, const Line &l2, Line &lres);

    // 直线偏移
    Line offsetline(const Line &line, double dx, double dy);

    // 直线沿垂线方向平移,平移量dis，左正右负
    Line verticalOffsetline(const Line &line, double dis);

    // 圆弧沿着圆心方向缩放平移,平移量dis，左正右负
    Arc verticalOffsetArc(const Arc &arc, double dis);

    // 圆上三点生成圆弧
    bool greatArcFrom3Point_a(Point start, Point mid, Point end, Arc &arc, bool iscircle);

    // 判断点在有向直线的哪一侧,左侧为1，右侧为-1
    int lineSideOfPoint(Point start, Point end, Point pt);

    // 计算与相交两线相切的圆弧
    std::vector<Arc> creatArcFromcrossLine(const Line &line1, const Line &line2, double radius);

    // 计算与相交两线相切的圆弧（给定四个点和半径）
    bool creatArcFromcrossLine(Point s1, Point e1, Point s2, Point e2, double radius, Arc &arc);

    // 计算与相交两线相切的圆弧
    bool creatArcFromcrossLine(Point start, Point mid, Point end, double radius, Arc &arc);

    // 判断一个点是否在闭合多边形内
    // polygon:顺序存储多边形的点，多边形第一个点重复录入
    bool isInPolygonClose(Point pt, std::vector<Point> polygon);

    // 判断一个点是否在闭合多边形内
    // polygon:顺序存储多边形的点，数组size即为多边形定点个数
    bool isInPolygon(Point pt, std::vector<Point> polygon);

    // 多边形扩大或缩小  使用CGAL接口 offse为正：外扩
    // polygon:顺序存储多边形的点，多边形第一个点重复录入
    std::vector<Polygon> zoomPolygonClose(std::vector<Point> polygon, double offset);

    // 多边形扩大或缩小  缺少尖锐角处理 offse为正：外扩
    // polygon:顺序存储多边形的点，多边形第一个点重复录入
    std::vector<Point> zoomPolygonClose2(std::vector<Point> polygon, double offset);

    // 多边形扩大或缩小  使用CGAL接口, offse为正：外扩
    // polygon:顺序存储多边形的点，数组size即为多边形定点个数
    std::vector<Polygon> zoomPolygon(std::vector<Point> polygon, double offset);

    // 多边形扩大或缩小 offse为正：外扩
    // polygon:顺序存储多边形的点，数组size即为多边形定点个数
    std::vector<Point> zoomPolygon2(std::vector<Point> polygon, double offset);

    // 三次bezier内插曲线
    std::vector<Point> bezierInterploation(std::vector<Point> controlpoints, double step_length = 0.05);

    // 简单bezier平滑线段交点
    std::vector<Point> beziersimplesmooth(std::vector<Point> controlpoints, double step_length = 0.05);

    // bezier平滑线段交点
    std::vector<Point> beziersmooth(std::vector<Point> controlpoints, double smooth_dis = 1.0, double step_length = 0.05);

    // bezier平滑线段交点
    std::vector<Point> beziersmooth(Point p0, Point p1, Point p2, double smooth_dis = 1.0, double step_length = 0.05);

    // 螺旋线辅助函数
    Point clothoidcooridnate(double A, double distance);

    // 螺旋线计算函数
    Point clothoid(double curveStart, double rate, double distance);

    // 螺旋线计算函数
    // 默认曲率从0开始，给定终点曲率，根据曲线长度的变化生成不同弯曲程度的曲线，输出终点坐标以及方位角
    Point clothoid(double curveEnd, double curveLength);

    // 综合平滑函数//通用模型
    std::vector<Point> comcurvefun(double minradius, std::vector<Point> controls, std::vector<Point> markpoints);

    // 综合平滑函数//标准三角形模型
    std::vector<Point> curvefun(double minradius, Point p0, Point p1, Point p2, std::vector<Point> markpoints);

    // 综合平滑函数//标准四点角平分线模型
    // std::vector<Point> curvefun(Point p0, Point p1, Point p2, Point p3, std::vector<Point> markpoints);

    // 计算圆弧和直线的交点
    std::vector<Point> getLineCrossArc(Line line, Arc arc);

    // 计算圆弧和线段的交点
    std::vector<Point> getSeglineCrossArc(Line Segline, Arc arc);

} // namespace Bezier
#endif
