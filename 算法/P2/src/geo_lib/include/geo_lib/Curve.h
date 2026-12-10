#ifndef GEO_LIB_CURVE_H
#define GEO_LIB_CURVE_H

#include <geo_lib/common.h>
#include <vector>
#include <cassert>
namespace Geolib
{
    class Curve
    {
    public:
        Curve()
            : _steps(100)
        {
        }
        virtual ~Curve()
        {
        }

    protected:
        std::vector<Geolib::Point> _way_points;

    public:
        void clear()
        {
            _nodes.clear();
            _way_points.clear();
            _distances.clear();
        }

        void add_way_point(const Geolib::Point &point)
        {
            _way_points.push_back(point);
            _on_way_point_added();
        }

    protected:
        void add_node(const Geolib::Point &node)
        {
            _nodes.push_back(node);

            if (_nodes.size() == 1)
            {
                _distances.push_back(0);
            }
            else
            {
                int new_node_index = _nodes.size() - 1;

                double segment_distance = (_nodes[new_node_index] - _nodes[new_node_index - 1]).length();
                _distances.push_back(segment_distance + _distances[new_node_index - 1]);
            }
        }
        virtual void _on_way_point_added() = 0;

    protected:
        std::vector<Geolib::Point> _nodes;
        std::vector<double> _distances;

    public:
        Geolib::Point node(int i) const { return _nodes[i]; }
        double length_from_starting_point(int i) const { return _distances[i]; }
        bool has_next_node(int i) const { return static_cast<int>(_nodes.size()) > i; }
        int node_count() const { return static_cast<int>(_nodes.size()); }
        bool is_empty() { return _nodes.empty(); }
        double total_length() const
        {
            assert(!_distances.empty());
            return _distances[_distances.size() - 1];
        }

    protected:
        int _steps;

    public:
        void increment_steps(int steps) { _steps += steps; }
        void set_steps(int steps) { _steps = steps; }
    };

    class BSpline : public Curve
    {
    public:
        BSpline()
            : Curve()
        {
        }
        virtual ~BSpline();

    protected:
        virtual void _on_way_point_added()
        {
            if (_way_points.size() < 4)
            {
                return;
            }

            int new_control_point_index = static_cast<int>(_way_points.size()) - 1;

            int pt = new_control_point_index - 3;

            for (int i = 0; i <= _steps; i++)
            {
                double u = (double)i / (double)_steps;

                add_node(interpolate(u, _way_points[pt], _way_points[pt + 1], _way_points[pt + 2], _way_points[pt + 3]));
            }
        }

    protected:
        Geolib::Point interpolate(double u, const Geolib::Point &P0, const Geolib::Point &P1, const Geolib::Point &P2, const Geolib::Point &P3)
        {
            Geolib::Point point;
            point = (P0 * (-1) + P1 * 3 - P2 * 3 + P3) * u * u * u / 6;
            point = point + (P0 * 3 - P1 * 6 + P2 * 3) * u * u / 6;
            point = point + (P0 * (-3) + P2 * 3) * u / 6;
            point = point + (P0 + P1 * 4 + P2) / 6;

            return point;
        }
    };
    class PolynomialSpiral
    {
    public:
        PolynomialSpiral(Point start, std::vector<double> coefficients, double length)
        //: Curve()
        {
            start_ = start;
            coefficients_ = coefficients;
            length_ = length;
            start_curvature_ = coefficients_[0];
            numIterations_ = 12;
        }
        //~PolynomialSpiral();

    protected:
        Point start_, end_;
        double length_, start_curvature_, end_curvature_;
        std::vector<double> coefficients_;
        int numIterations_;

    public:
        Point CalculatePosture2D(double s, double &curvature)
        {
            curvature = CalculateCurvature(s);
            return CalculatePose2D(s);
        }
        double CalculateCurvature(double s)
        {
            double result = 0;
            int numTerms = coefficients_.size();

            for (int i = 0; i < numTerms; i++)
            {
                result += coefficients_[i] * pow(s, i);
            }

            return result;
        }
        Point CalculatePose2D(double s)
        {
            // double x = 0, y = 0;

            double h = s / ((double)numIterations_ - 1);
            double IntCos = 0, IntSin = 0;
            double left = 0, right = 0, mid = 0;
            double pl = 0, pm = 0, pr = 0;

            for (int i = 0; i < numIterations_ - 1; i++)
            {
                left = i * h;
                right = (i + 1) * h;
                mid = (left + right) / 2.0;

                pl = CalculateDirection(left);
                pm = CalculateDirection(mid);
                pr = CalculateDirection(right);

                IntCos += (h / 6.0) * (cos(pl) + 4 * cos(pm) + cos(pr));
                IntSin += (h / 6.0) * (sin(pl) + 4 * sin(pm) + sin(pr));
            }
            return Point(start_.x + IntCos, start_.y + IntSin, CalculateDirection(s));
        }
        double CalculateDirection(double s)
        {
            double result = 0;
            int numTerms = coefficients_.size();

            for (int i = 0; i < numTerms; i++)
            {
                result += (coefficients_[i] * pow(s, i + 1)) / (i + 1);
            }

            result += start_.th;

            return result;
        }
    };

}

#endif