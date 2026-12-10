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
#ifndef GEO_LIB_LINE_H
#define GEO_LIB_LINE_H

#include <assert.h>
#include <math.h>
#include <vector>
#include <limits>
#include <stddef.h>
#include <stdio.h>
#include <stdio.h>
#include <geo_lib/common.h>

#define GEOLIB_FUZZY_EPSILON 0.0001
#define GEOLIB_DEFAULT_INTERVALS 10
#define GEOLIB_DEFAULT_MAX_ITERATIONS 15

namespace Geolib
{

    class Line
    {
    public:
        Line() : a_(0), b_(0), c_(0), issegment_(false)
        {
        }
        Line(const Line &l) : start_(l.start_), end_(l.end_), a_(l.a_), b_(l.b_), c_(l.c_), issegment_(l.issegment_)
        {
            assert(a_ || b_);
        }
        Line(double a, double b, double c) : a_(a), b_(b), c_(c), issegment_(false)
        {
            assert(a_ || b_);
        }
        bool cal_abc()
        {
            a_ = end_.y - start_.y;
            b_ = start_.x - end_.x;
            c_ = end_.x * start_.y - start_.x * end_.y;
            return true;
        }
        Line(const Point &startpoint, const Point &endpoint, bool issegment = true)
        {
            start_ = startpoint;
            end_ = endpoint;
            a_ = 0;
            b_ = 0;
            c_ = 0;
            issegment_ = issegment;
            cal_abc();
            if (!a_ && !b_)
            {
                printf("(%.4f %.4f) (%.4f %.4f)\n", startpoint.x, startpoint.y, endpoint.x, endpoint.y);
            }
            assert(a_ || b_);
        }
        Point getPointAt(double t)
        {
            if (!b_)
                return Point(-c_ / a_, 0);
            if (!a_)
                return Point(0, -c_ / b_);
            return Point(t, -(a_ * t + c_) / b_);
        }
        Point getDirection()
        {
            if (!b_)
                return Point(0, 1);
            if (!a_)
                return Point(1, 0);
            return Point(-b_, a_);
        }
        double distance(const Point &pt)
        {
            return fabs((a_ * pt.x + b_ * pt.y + c_) / sqrt(a_ * a_ + b_ * b_));
        }

        void update_c(const Point &pt)
        {
            c_ = -a_ * pt.x - b_ * pt.y;
        }
        void printfLine()
        {
            printf("line: a:%.2f b:%.2f c:%.2f\n", a_, b_, c_);
        }

        double getlength()
        {
            if (!issegment_)
                return 0;
            return start_.distance(end_);
        }

    public:
        Point start_, end_;
        double a_, b_, c_;
        bool issegment_;
    };

} // namespace Line
#endif
