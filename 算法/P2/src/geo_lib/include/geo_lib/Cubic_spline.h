#ifndef GEO_LIB_CUBIC_SPLINE_H
#define GEO_LIB_CUBIC_SPLINE_H

#include <geo_lib/common.h>
#include <vector>
#include <cassert>
#include <map>
#include <Eigen/Core>
#include <Eigen/Dense>

namespace Geolib
{

#define NX 10
    // #define NU 3

#define NB 13 // max number of bounds
#define NPC 3 // number of polytopic constraints
#define NS 3

    static constexpr int N = 60;
    static constexpr double INF = 1E5;
    static constexpr int N_SPLINE = 5000;
    static constexpr double RES = 0.05;

    struct StateInputIndex
    {
        int X = 0;
        int Y = 1;
        int phi = 2;
        int vx = 3;
        int vy = 4;
        int r = 5;
        int s = 6;
        int D = 7;
        int delta = 8;
        int vs = 9;

        int dD = 0;
        int dDelta = 1;
        int dVs = 2;

        int con_track = 0;
        int con_tire = 1;
        int con_alpha = 2;
    };

    static const StateInputIndex si_index;

    struct SplineParams
    {
        Eigen::VectorXd a;
        Eigen::VectorXd b;
        Eigen::VectorXd c;
        Eigen::VectorXd d;
    };
    // input data for spline
    struct SplineData
    {
        Eigen::VectorXd x_data; // x data
        Eigen::VectorXd y_data; // y data
        int n_points;           // number of points
        bool is_regular;        // regular (1) or irregular (0) spaced points in x direction
        double delta_x;         // spacing of regular space points
        std::map<double, int> x_map;
    };

    class CubicSpline
    {
    public:
        void genSpline(const Eigen::VectorXd &x_in, const Eigen::VectorXd &y_in, bool is_regular);
        double getPoint(double x) const;
        double getDerivative(double x) const;
        double getSecondDerivative(double x) const;

        CubicSpline();

    private:
        bool data_set_;

        void setRegularData(const Eigen::VectorXd &x_in, const Eigen::VectorXd &y_in, double delta_x);
        void setData(const Eigen::VectorXd &x_in, const Eigen::VectorXd &y_in);
        bool compSplineParams();
        int getIndex(double x) const;
        double unwrapInput(double x) const;

        SplineParams spline_params_;
        SplineData spline_data_;
    };
    CubicSpline::CubicSpline()
        : data_set_(false)
    {
    }

    void CubicSpline::setRegularData(const Eigen::VectorXd &x_in, const Eigen::VectorXd &y_in, const double delta_x)
    {
        // if x and y have same length, stare given data in spline data struct
        if (x_in.size() == y_in.size())
        {
            spline_data_.x_data = x_in;
            spline_data_.y_data = y_in;
            spline_data_.n_points = x_in.size();
            spline_data_.is_regular = true;
            spline_data_.delta_x = delta_x;

            data_set_ = true;
        }
        else
        {
            ////std::cout << "input data does not have the same length" << std::endl;
        }
    }

    void CubicSpline::setData(const Eigen::VectorXd &x_in, const Eigen::VectorXd &y_in)
    {
        // if x and y have same length, stare given data in spline data struct
        if (x_in.size() == y_in.size())
        {
            spline_data_.x_data = x_in;
            spline_data_.y_data = y_in;
            spline_data_.n_points = x_in.size();
            spline_data_.is_regular = false;
            spline_data_.delta_x = 0;
            for (int i = 0; i < x_in.size(); i++)
            {
                spline_data_.x_map[x_in(i)] = i;
            }

            data_set_ = true;
        }
        else
        {
            ////std::cout << "input data does not have the same length" << std::endl;
        }
    }

    bool CubicSpline::compSplineParams()
    {
        // compute spline parameters parameters
        // code is a replica of the wiki code
        if (!data_set_)
        {
            return false;
        }
        // spline parameters from parameter struct initialized to zero
        spline_params_.a.setZero(spline_data_.n_points);
        spline_params_.b.setZero(spline_data_.n_points - 1);
        spline_params_.c.setZero(spline_data_.n_points);
        spline_params_.d.setZero(spline_data_.n_points - 1);

        // additional variables used to compute a,b,c,d
        Eigen::VectorXd mu, h, alpha, l, z;
        mu.setZero(spline_data_.n_points - 1);
        h.setZero(spline_data_.n_points - 1);
        alpha.setZero(spline_data_.n_points - 1);
        l.setZero(spline_data_.n_points);
        z.setZero(spline_data_.n_points);

        // a is equal to y data
        spline_params_.a = spline_data_.y_data;
        // compute h as diff of x data
        for (int i = 0; i < spline_data_.n_points - 1; i++)
        {
            h(i) = spline_data_.x_data(i + 1) - spline_data_.x_data(i);
        }
        // compute alpha
        for (int i = 1; i < spline_data_.n_points - 1; i++)
        {
            alpha(i) = 3.0 / h(i) * (spline_params_.a(i + 1) - spline_params_.a(i)) - 3.0 / h(i - 1) * (spline_params_.a(i) - spline_params_.a(i - 1));
        }

        // compute l, mu, and z
        l(0) = 1.0;
        mu(0) = 0.0;
        z(0) = 0.0;
        for (int i = 1; i < spline_data_.n_points - 1; i++)
        {
            l(i) = 2.0 * (spline_data_.x_data(i + 1) - spline_data_.x_data(i - 1)) - h(i - 1) * mu(i - 1);
            mu(i) = h(i) / l(i);
            z(i) = (alpha(i) - h(i - 1) * z(i - 1)) / l(i);
        }
        l(spline_data_.n_points - 1) = 1.0;
        z(spline_data_.n_points - 1) = 0.0;

        // compute b,c,d data given the previous work
        spline_params_.c(spline_data_.n_points - 1) = 0.0;

        for (int i = spline_data_.n_points - 2; i >= 0; i--)
        {
            spline_params_.c(i) = z(i) - mu(i) * spline_params_.c(i + 1);
            spline_params_.b(i) = (spline_params_.a(i + 1) - spline_params_.a(i)) / h(i) - (h(i) * (spline_params_.c(i + 1) + 2.0 * spline_params_.c(i))) / 3.0;
            spline_params_.d(i) = (spline_params_.c(i + 1) - spline_params_.c(i)) / (3.0 * h(i));
        }

        return true;
    }

    int CubicSpline::getIndex(const double x) const
    {
        // given a x value find the closest point in the spline to evalute it
        // special case if x is regularly space
        // assumes wrapped data!

        // if special case of end points
        if (x == spline_data_.x_data(spline_data_.n_points - 1))
        {
            return spline_data_.n_points - 1;
        }
        // if regular index can be found by rounding
        if (spline_data_.is_regular == 1)
        {
            return int(floor(x / spline_data_.delta_x));
        }
        // if irregular index need to be searched
        else
        {
            auto min_it = spline_data_.x_map.upper_bound(x);
            if (min_it == spline_data_.x_map.end())
                return -1;
            else
            {
                return min_it->second - 1;
            }
        }
    }
    double CubicSpline::unwrapInput(double x) const
    {
        double x_max = spline_data_.x_data(spline_data_.n_points - 1);
        return x - x_max * std::floor(x / x_max);
    }

    void CubicSpline::genSpline(const Eigen::VectorXd &x_in, const Eigen::VectorXd &y_in, const bool is_regular)
    {
        // given x and y data generate spline
        // special case for regular or irregular spaced data points in x
        // if regular the spacing in x is given by deltaX

        // store data in data struct
        if (is_regular)
        {
            double delta_x = x_in(1) - x_in(0);
            setRegularData(x_in, y_in, delta_x);
        }
        else
        {
            setData(x_in, y_in);
        }
        // given data compute spline parameters

        bool succes = compSplineParams();

        // TODO if succes is flase call exeption
    }

    double CubicSpline::getPoint(double x) const
    {
        // evaluation of spline a x
        int index;
        double x_i;
        double dx, dx2, dx3;
        // wrape input to data -> x data needs start at 0 and contain end point!!!
        x = unwrapInput(x);
        // compute index
        index = getIndex(x);
        // access previous points
        x_i = spline_data_.x_data(index);
        // compute diff to point and it's powers
        dx = x - x_i;
        dx2 = dx * dx;
        dx3 = dx * dx2;
        // return spline value y = a + b dx + c dx^2 + d dx^3
        return spline_params_.a(index) + spline_params_.b(index) * dx + spline_params_.c(index) * dx2 + spline_params_.d(index) * dx3;
    }

    double CubicSpline::getDerivative(double x) const
    {
        // evaluate first derivative of spline
        // identical to noram spline with y' = b + 2 c dx + 3 d dx^2
        int index;
        double x_i;
        double dx, dx2;

        x = unwrapInput(x);
        index = getIndex(x);
        x_i = spline_data_.x_data(index);

        dx = x - x_i;
        dx2 = dx * dx;
        // y' = b + 2 c dx + 3 d dx^2
        return spline_params_.b(index) + 2.0 * spline_params_.c(index) * dx + 3.0 * spline_params_.d(index) * dx2;
    }

    double CubicSpline::getSecondDerivative(double x) const
    {
        // evaluate second derivative of spline
        // identical to noram spline with y' = 2 c + 6 d dx
        int index;
        double x_i;
        double dx;

        x = unwrapInput(x);
        index = getIndex(x);
        x_i = spline_data_.x_data(index);

        dx = x - x_i;
        // y' = 2 c + 6 d dx
        return 2.0 * spline_params_.c(index) + 6.0 * spline_params_.d(index) * dx;
    }

    struct RawPath
    {
        Eigen::VectorXd X;
        Eigen::VectorXd Y;
    };
    // data struct
    struct PathData
    {
        Eigen::VectorXd X;
        Eigen::VectorXd Y;
        Eigen::VectorXd s;
        int n_points;
    };

    class ArcLengthSpline
    {
    public:
        // X and Y spline used for final spline fit
        void gen2DSpline(const std::vector<Geolib::Point> data);
        void gen2DSpline(const Eigen::VectorXd &X, const Eigen::VectorXd &Y);
        Eigen::Vector2d getPostion(double) const;
        Geolib::Point getGeoPostion(double) const;
        Eigen::Vector2d getDerivative(double) const;
        Geolib::Point getGeoDerivative(double) const;
        Eigen::Vector2d getSecondDerivative(double) const;
        Geolib::Point getGeoSecondDerivative(double) const;
        double getLength() const;
        // double porjectOnSpline(const State &x) const;

        ArcLengthSpline();
        // ArcLengthSpline(const PathToJson &path);
        //  void setParam(const Param &param) { param_ = param; };

    private:
        void setData(const Eigen::VectorXd &X_in, const Eigen::VectorXd &Y_in);
        void setRegularData(const Eigen::VectorXd &X_in, const Eigen::VectorXd &Y_in, const Eigen::VectorXd &s_in);
        Eigen::VectorXd compArcLength(const Eigen::VectorXd &X_in, const Eigen::VectorXd &Y_in) const;
        PathData resamplePath(const CubicSpline &initial_spline_x, const CubicSpline &initial_spline_y, double total_arc_length) const;
        RawPath outlierRemoval(const Eigen::VectorXd &X_original, const Eigen::VectorXd &Y_original) const;
        void fitSpline(const Eigen::VectorXd &X, const Eigen::VectorXd &Y);
        double unwrapInput(double x) const;

        PathData path_data_; // initial data and data used for successive fitting
                             //    PathData pathDataFinal; // final data
        CubicSpline spline_x_;
        CubicSpline spline_y_;
        // Param param_;
        double all_length_;
        Geolib::Point end_point_;
    };
    ArcLengthSpline::ArcLengthSpline()
    {
    }

    void ArcLengthSpline::setData(const Eigen::VectorXd &X_in, const Eigen::VectorXd &Y_in)
    {
        // set input data if x and y have same length
        // compute arc length based on an piecewise linear approximation
        if (X_in.size() == Y_in.size())
        {
            path_data_.X = X_in;
            path_data_.Y = Y_in;
            path_data_.n_points = X_in.size();
            path_data_.s = compArcLength(X_in, Y_in);
        }
        else
        {
            // std::cout << "input data does not have the same length" << std::endl;
        }
    }

    void ArcLengthSpline::setRegularData(const Eigen::VectorXd &X_in, const Eigen::VectorXd &Y_in, const Eigen::VectorXd &s_in)
    {
        // set final x-y data if x and y have same length
        // x-y points are space such that they are very close to arc length parametrized
        if (X_in.size() == Y_in.size())
        {
            path_data_.X = X_in;
            path_data_.Y = Y_in;
            path_data_.n_points = X_in.size();
            path_data_.s = s_in;
        }
        else
        {
            // std::cout << "input data does not have the same length" << std::endl;
        }
    }

    Eigen::VectorXd ArcLengthSpline::compArcLength(const Eigen::VectorXd &X_in, const Eigen::VectorXd &Y_in) const
    {
        // compute arc length based on straight line distance between the data points
        double dx, dy;
        double dist;

        int n_points = X_in.size();
        // initailize s as zero
        Eigen::VectorXd s;
        s.setZero(n_points);
        //    //std::cout << X_in << std::endl;
        for (int i = 0; i < n_points - 1; i++)
        {
            dx = X_in(i + 1) - X_in(i);
            dy = Y_in(i + 1) - Y_in(i);
            dist = std::sqrt(dx * dx + dy * dy); // dist is straight line distance between points
            s(i + 1) = s(i) + dist;              // s is cumulative sum of dist
        }
        //    //std::cout << s_in << std::endl;
        return s;
    }

    PathData ArcLengthSpline::resamplePath(const CubicSpline &initial_spline_x, const CubicSpline &initial_spline_y, const double total_arc_length) const
    {
        // re-sample arc length parametrized X-Y spline path with N_spline data points
        // using equidistant arc length values
        // successively re-sample, computing the arc length and then fit the path should
        // result in close to equidistant points w.r.t. arc length

        // s -> "arc length" where points should be extracted
        // equilly spaced between 0 and current length of path
        PathData resampled_path;
        int point_num = total_arc_length / RES + 1;
        resampled_path.n_points = point_num;
        resampled_path.s.setLinSpaced(point_num, 0, total_arc_length);

        // initialize new points as zero
        resampled_path.X.setZero(point_num);
        resampled_path.Y.setZero(point_num);

        // extract X-Y points
        for (int i = 0; i < point_num; i++)
        {
            resampled_path.X(i) = initial_spline_x.getPoint(resampled_path.s(i));
            resampled_path.Y(i) = initial_spline_y.getPoint(resampled_path.s(i));
        }
        return resampled_path;
    }

    RawPath ArcLengthSpline::outlierRemoval(const Eigen::VectorXd &X_original, const Eigen::VectorXd &Y_original) const
    {

        // remove points which are not at all equally spaced, to avoid fitting problems

        // compute mean distance between points and then process the points such that points
        // are not closer than 0.75 the mean distance

        double dx, dy;           // difference between points in x and y
        Eigen::VectorXd distVec; // vector with all the distances
        double meanDist;         // mean distance
        double dist;             // temp variable for distance
        RawPath resampled_path;
        int k = 0; // indecies
        int j = 0;

        if (X_original.size() != Y_original.size())
        {
            // error
        }
        //    //std::cout << X_original << std::endl;

        int n_points = X_original.size();

        // initialize with zero
        resampled_path.X.setZero(n_points);
        resampled_path.Y.setZero(n_points);

        // compute distance between points in X-Y data
        distVec.setZero(n_points - 1);
        for (int i = 0; i < n_points - 1; i++)
        {
            dx = X_original(i + 1) - X_original(i);
            dy = Y_original(i + 1) - Y_original(i);
            distVec(i) = std::sqrt(dx * dx + dy * dy);
        }
        // compute mean distance between points
        meanDist = distVec.sum() / (n_points - 1);

        // compute the new points
        // start point is the original start point
        resampled_path.X(k) = X_original(k);
        resampled_path.Y(k) = Y_original(k);
        k++;
        for (int i = 1; i < n_points - 1; i++)
        {
            // compute distance between currently checked point and the one last added to the new X-Y path
            dx = X_original(i) - X_original(j);
            dy = Y_original(i) - Y_original(j);
            dist = std::sqrt(dx * dx + dy * dy);
            // if this distance is smaller than 0.7 the mean distance add this point to the new X-Y path
            if (dist >= 0.7 * meanDist)
            {
                resampled_path.X(k) = X_original(i);
                resampled_path.Y(k) = Y_original(i);
                k++;
                j = i;
            }
        }
        // always add the last point
        resampled_path.X(k) = X_original(n_points - 1);
        resampled_path.Y(k) = Y_original(n_points - 1);
        k++;

        //    //std::cout << "not resiszed " << X_new.transpose() << std::endl;
        // set the new X-Y data
        //    setData(X.head(k),Y.head(k));
        resampled_path.X.conservativeResize(k);
        resampled_path.Y.conservativeResize(k);

        //    //std::cout << "resiszed " << X_new.transpose()  << std::endl;
        return resampled_path;
    }

    double ArcLengthSpline::unwrapInput(double x) const
    {
        double x_max = getLength();
        return x - x_max * std::floor(x / x_max);
    }

    void ArcLengthSpline::fitSpline(const Eigen::VectorXd &X, const Eigen::VectorXd &Y)
    {
        // successively fit spline -> re-sample path -> compute arc length
        // temporary spline class only used for fitting
        Eigen::VectorXd s_approximation;
        PathData first_refined_path, second_refined_path;
        double total_arc_length;
        // for(int i=0;i<X.size();i++)
        // {
        //     printf("%d:  %.2f %.2f\n",i,X(i),Y(i));
        // }
        s_approximation = compArcLength(X, Y);
        ////std::cout << s_approximation << std::endl;
        total_arc_length = s_approximation(s_approximation.size() - 1);
        // printf("first length %.2f\n",total_arc_length);
        all_length_ = total_arc_length;
        CubicSpline first_spline_x, first_spline_y;
        CubicSpline second_spline_x, second_spline_y;
        // 1. spline fit
        first_spline_x.genSpline(s_approximation, X, false);
        first_spline_y.genSpline(s_approximation, Y, false);
        // 1. re-sample
        first_refined_path = resamplePath(first_spline_x, first_spline_y, total_arc_length);
        s_approximation = compArcLength(first_refined_path.X, first_refined_path.Y);

        total_arc_length = s_approximation(s_approximation.size() - 1);
        // printf("second length %.2f\n",s_approximation(s_approximation.size()-2));
        all_length_ = s_approximation(s_approximation.size() - 2);
        ////////////////////////////////////////////
        // 2. spline fit
        second_spline_x.genSpline(s_approximation, first_refined_path.X, false);
        second_spline_y.genSpline(s_approximation, first_refined_path.Y, false);
        // 2. re-sample
        second_refined_path = resamplePath(second_spline_x, second_spline_y, total_arc_length);
        ////////////////////////////////////////////
        setRegularData(second_refined_path.X, second_refined_path.Y, second_refined_path.s);
        //   setData(second_refined_path.X,second_refined_path.Y);
        // Final spline fit with fixed Delta_s
        spline_x_.genSpline(path_data_.s, path_data_.X, true);
        spline_y_.genSpline(path_data_.s, path_data_.Y, true);
    }
    void ArcLengthSpline::gen2DSpline(const std::vector<Geolib::Point> data)
    {
        const int data_size = data.size();
        Eigen::VectorXd xx(data_size);
        Eigen::VectorXd yy(data_size);
        for (int i = 0; i < data_size; i++)
        {
            // printf("######%d   %.2f  %.2f\n",i,data[i].x,data[i].y);
            xx[i] = data[i].x;
            yy[i] = data[i].y;
        }
        end_point_ = data[data_size - 1];
        gen2DSpline(xx, yy);
    }
    void ArcLengthSpline::gen2DSpline(const Eigen::VectorXd &X, const Eigen::VectorXd &Y)
    {
        // generate 2-D arc length parametrized spline given X-Y data

        // remove outliers, depending on how iregular the points are this can help
        RawPath clean_path;
        clean_path = outlierRemoval(X, Y);
        // successively fit spline and re-sample
        fitSpline(clean_path.X, clean_path.Y);
    }

    Geolib::Point ArcLengthSpline::getGeoPostion(const double s) const
    {
        Geolib::Point pt;
        pt.x = spline_x_.getPoint(s);
        pt.y = spline_y_.getPoint(s);
        return pt;
    }

    Eigen::Vector2d ArcLengthSpline::getPostion(const double s) const
    {
        Eigen::Vector2d s_path;
        s_path(0) = spline_x_.getPoint(s);
        s_path(1) = spline_y_.getPoint(s);

        return s_path;
    }

    Geolib::Point ArcLengthSpline::getGeoDerivative(const double s) const
    {
        Geolib::Point pt;
        pt.x = spline_x_.getDerivative(s);
        pt.y = spline_y_.getDerivative(s);
        return pt;
    }

    Eigen::Vector2d ArcLengthSpline::getDerivative(const double s) const
    {
        Eigen::Vector2d ds_path;
        ds_path(0) = spline_x_.getDerivative(s);
        ds_path(1) = spline_y_.getDerivative(s);

        return ds_path;
    }

    Geolib::Point ArcLengthSpline::getGeoSecondDerivative(const double s) const
    {
        Geolib::Point pt;
        pt.x = spline_x_.getSecondDerivative(s);
        pt.y = spline_y_.getSecondDerivative(s);
        return pt;
    }

    Eigen::Vector2d ArcLengthSpline::getSecondDerivative(const double s) const
    {
        Eigen::Vector2d dds_path;
        dds_path(0) = spline_x_.getSecondDerivative(s);
        dds_path(1) = spline_y_.getSecondDerivative(s);

        return dds_path;
    }

    double ArcLengthSpline::getLength() const
    {
        // return path_data_.s(path_data_.n_points-1);
        return all_length_;
    }

}

#endif