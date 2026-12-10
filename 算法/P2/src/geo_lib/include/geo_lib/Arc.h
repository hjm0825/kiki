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
#ifndef GEO_LIB_ARC_H
#define GEO_LIB_ARC_H

#include <assert.h>
#include <math.h>
#include <vector>
#include <limits>
#include <stddef.h>
#include <stdio.h>
#include <stdio.h>
#include <geo_lib/common.h>
#include <geo_lib/Line.h>

#define GEOLIB_FUZZY_EPSILON 0.0001
#define GEOLIB_DEFAULT_INTERVALS 10
#define GEOLIB_DEFAULT_MAX_ITERATIONS 15

namespace Geolib
{

    class Arc
    {
    public:
        // 注意弧线的半径是带有方向的
        Arc() : center_(Point(0, 0)), radius_(0), start_yaw_(0), end_yaw_(0)
        {
            // start_curvature_ = 0.0;
            // res_ = 0.1;
            // curvDot_ = 0.05;
            // start_yaw_ = 0.0;
        }

        Arc(const Point &center, double radius, double start_yaw2, double end_yaw2) : center_(center), radius_(radius)
        {
            Point start_poit = center + Point(fabs(radius_) * cos(start_yaw2), fabs(radius_) * sin(start_yaw2));
            Point end_poit = center + Point(fabs(radius_) * cos(end_yaw2), fabs(radius_) * sin(end_yaw2));
            start_ = start_poit;
            end_ = end_poit;
            double start_yaw = (start_ - center).angle();
            double end_yaw = (end_ - center).angle();
            if (radius_ > 0) // 逆时针
            {
                // while(start_yaw < 0) start_yaw += 2 * M_PI;
                // while(end_yaw < start_yaw) end_yaw += 2 * M_PI;
            }
            else
            {
                // while(start_yaw > 0) start_yaw -= 2 * M_PI;
                // while(end_yaw > start_yaw) end_yaw -= 2 * M_PI;
            }
            start_yaw_ = start_yaw;
            end_yaw_ = end_yaw;
            dyaw_ = end_yaw_ - start_yaw_;
        }
        Arc(const Point &center, double radius, const Point &start_poit, const Point &end_poit, bool isoverPi = false) : center_(center), radius_(radius)
        {
            start_ = start_poit;
            end_ = end_poit;
            double start_yaw = (start_ - center).angle();
            double end_yaw = (end_ - center).angle();
            while (start_yaw > end_yaw)
            {
                start_yaw -= 2 * M_PI;
            }
            while (start_yaw < -2 * M_PI)
            {
                start_yaw += 2 * M_PI;
                end_yaw += 2 * M_PI;
            }
            if (radius_ > 0) // 逆时针
            {
                // while(start_yaw < 0) start_yaw += 2 * M_PI;
                // while(end_yaw < start_yaw) end_yaw += 2 * M_PI;
            }
            else
            {
                // while(start_yaw > 0) start_yaw -= 2 * M_PI;
                // while(end_yaw > start_yaw) end_yaw -= 2 * M_PI;
            }
            // printf("$$$$$$$$$$ %.2f  %.2f\n",start_yaw,end_yaw);
            start_yaw_ = start_yaw;
            end_yaw_ = end_yaw;
            dyaw_ = end_yaw_ - start_yaw_;
        }
        double getdtfromdis(double dis)
        {
            double yaw = fabs(dis) / fabs(radius_);
            return yaw / fabs(dyaw_);
        }
        Point getPointAt(double t)
        {
            if (t > 1)
                t = 1;
            if (t < 0)
                t = 0;
            Point pt;
            double yaw = start_yaw_ + t * dyaw_;
            if (radius_ < 0)
                yaw = end_yaw_ + (1 - t) * (start_yaw_ + 2 * M_PI - end_yaw_);
            pt.x = fabs(radius_) * cos(yaw);
            pt.y = fabs(radius_) * sin(yaw);
            pt = pt + center_;
            return pt;
        }
        double getYawAt(double t)
        {
            Point pt = getPointAt(t);
            double yaw = atan2(pt.y - center_.y, pt.x - center_.x);
            bool clock = radius_ < 0;
            yaw += M_PI / 2.0 * (1 - 2 * clock);
            if (yaw > M_PI)
                yaw -= 2 * M_PI;
            if (yaw < -M_PI)
                yaw += 2 * M_PI;
            return yaw;
        }
        double getlength()
        {
            if (start_yaw_ == end_yaw_ && start_yaw_)
                return 2 * M_PI * fabs(radius_);
            double tyaw = fabs(dyaw_);
            while (tyaw > 2 * M_PI)
                tyaw -= 2 * M_PI;
            if (radius_ < 0)
                tyaw = 2 * M_PI - tyaw;
            // printf("dyaw: %.2f\n",tyaw);
            return tyaw * fabs(radius_);
        }

    public:
        Point center_, start_, end_;
        double radius_, start_yaw_, end_yaw_, dyaw_;
    };

    // template<size_t N>
    // const BinomialCoefficients<N> Arc<N>::binomialCoefficients = BinomialCoefficients<N>();

    // template<size_t N>
    // const PolynomialCoefficients<N> Arc<N>::polynomialCoefficients = PolynomialCoefficients<N>();

    class GeoBezier
    {
    public:
        GeoBezier(const std::vector<Point> &controls)
        {
            assert(control_points_.size() < 3);
            control_points_ = controls;
        }
        void setPoints(const std::vector<Point> &controls)
        {
            assert(control_points_.size() < 3);
            control_points_ = controls;
        }
        int geofactorial(int num)
        {
            if (num <= 1)
            {
                return 1;
            }
            else
            {
                return num * geofactorial(num - 1);
            }
        }
        Point getPoint(double t)
        {
            double x = 0.0, y = 0.0;
            int n = control_points_.size() - 1;
            for (int i = 0; i < (int)control_points_.size(); i++)
            {
                double cx = control_points_[i].x;
                double cy = control_points_[i].y;
                if (!i)
                {
                    x += cx * pow((1 - t), n - i) * pow(t, i);
                    y += cy * pow((1 - t), n - i) * pow(t, i);
                }
                else
                {
                    x += geofactorial(n) / geofactorial(i) / geofactorial(n - i) * cx * pow((1 - t), n - i) * pow(t, i);
                    y += geofactorial(n) / geofactorial(i) / geofactorial(n - i) * cy * pow((1 - t), n - i) * pow(t, i);
                }
            }
            return Point(x, y);
        }
        double getLength()
        {
            double l = 0.0;
            Point ps = control_points_[0];
            for (double t = 0.0; t <= 1; t += 0.01)
            {
                Point pc = getPoint(t);
                l += ps.distance(pc);
                ps = pc;
            }
            return l;
        }
        std::vector<Point> innerCom(double res)
        {
            // double length = getLength();
            // int npoint = length/res + 1;
            std::vector<Point> respoints;
            respoints.push_back(control_points_[0]);
            Point ps = control_points_[0];
            for (double t = 0.0; t <= 1; t += 0.001)
            {
                Point pc = getPoint(t);
                double dis = ps.distance(pc);
                if (dis >= res)
                {
                    respoints.push_back(pc);
                    ps = pc;
                }
            }
            respoints.push_back(control_points_[control_points_.size() - 1]);
            respoints[0].th = (control_points_[1] - control_points_[0]).angle();
            respoints[respoints.size() - 1].th = (control_points_[control_points_.size() - 1] - control_points_[control_points_.size() - 2]).angle();
            for (int i = 1; i < (int)respoints.size() - 1; i++)
            {
                respoints[i].th = (respoints[i + 1] - respoints[i]).angle();
            }
            respoints[respoints.size() - 1].th = respoints[respoints.size() - 2].th;
            return respoints;
        }
        double getDerivative(double x);

        // double getSecondDerivative(double x) const;

    public:
        std::vector<Point> control_points_;
    };

} // namespace Arc
#endif
