#include "path_detail.hpp"
#include <algorithm>
#include <cmath>
#include <tuple>

namespace p2::product::motion_detail {
namespace {
struct Gap { double low{}, high{}; };
struct Band { double first{}, last{}; std::vector<Gap> gaps; };

std::vector<Band> allowed(const MotionProblem& p,const std::vector<Barrier>& blocks) {
    const auto& r=p.world.route;
    const auto& car=p.world.vehicle;
    const auto& c=p.constraints;
    std::vector<Band> bands;
    // Keep the whole connected manoeuvre until its return is complete.
    // Dropping its first offset while the next ramp is in progress changes
    // the reference and can invalidate a previously reachable turn.
    const auto ramp=p.config.lane_change_m;
    auto first=std::find_if(blocks.begin(),blocks.end(),[&](const Barrier& b) {
        return b.entry<p.terminal_s && b.exit+ramp>c.station;
    });
    if (first==blocks.end()) return bands;
    while (first!=blocks.begin() && (first-1)->exit+ramp>=first->entry) --first;
    for (auto it=first;it!=blocks.end();++it) {
        const auto& b=*it;
        if (b.entry>=p.terminal_s) continue;
        if (bands.empty() || b.entry>bands.back().last) {
            bands.push_back({b.entry,b.exit,{{-space::inf,space::inf}}});
        }
        auto& band=bands.back();
        band.last=std::max(b.exit,band.last);
        std::vector<Gap> next;
        for (const auto& g:band.gaps) {
            if (g.low<b.low) next.push_back({g.low,std::min(g.high,b.low)});
            if (g.high>b.high) next.push_back({std::max(g.low,b.high),g.high});
        }
        band.gaps=std::move(next);
    }
    for (auto& band:bands) {
        double left=space::inf,right=space::inf;
        const double finish=std::min(band.last,p.terminal_s);
        for (double s=std::max(0.,band.first);s<=finish+0.25;s+=0.25) {
            auto q=space::sample(r,std::min(s,finish));
            if (!c.borrow_left || (!q.borrow_left && p.world.road!=RoadUse::OpenYard))
                q.left=std::min(p.world.lane_left,q.left);
            if (!c.borrow_right || (!q.borrow_right && p.world.road!=RoadUse::OpenYard))
                q.right=std::min(p.world.lane_right,q.right);
            left=std::min(left,q.left-car.left-c.margin_m-0.04);
            right=std::min(right,q.right-car.right-c.margin_m-0.04);
        }
        for (auto& g:band.gaps) {
            g.low=std::max(g.low,-right);
            g.high=std::min(g.high,left);
        }
        band.gaps.erase(std::remove_if(band.gaps.begin(),band.gaps.end(),
            [](const Gap& g){return g.low>g.high;}),band.gaps.end());
    }
    return bands;
}

double choose(const Gap& g) {
    if (g.low<=0. && g.high>=0.) return 0.;
    const double pad=std::min(0.55,0.5*(g.high-g.low));
    return g.low>0 ? g.low+pad : g.high-pad;
}

Curve shape(const MotionProblem& p,const std::vector<Band>& bands,int preference,bool rejoin) {
    const auto& c=p.constraints;
    const double ramp=p.config.lane_change_m;
    Curve result;
    result.id=std::string(preference>0 ? "positive" : preference<0 ? "negative" : "nearest") +
              (rejoin ? "_intermediate" : "_continuous");
    double last=0.;
    for (const auto& band:bands) {
        if (band.gaps.empty()) {
            result.denial="sealed_downstream";
            return result;
        }
        double offset=0.;
        double cost=space::inf;
        for (const auto& g:band.gaps) {
            double y=choose(g);
            if (!rejoin && last>=g.low && last<=g.high) y=last;
            else if (!rejoin && last!=0.) {
                // Preserve lateral continuity across staggered obstacles.
                // A full rejoin here may violate steering curvature.
                const double pad=std::min(0.55,0.5*(g.high-g.low));
                y=std::clamp(last,g.low+pad,g.high-pad);
            }
            // Generate hypotheses for both sides. The independent inspection
            // and the full-trajectory score decide which one may execute.
            const double skew=preference && preference*y<0. ? 1000. : 0.;
            const double distance=std::abs(y)+skew+(rejoin ? 0. : std::abs(last-y));
            if (distance<cost) { cost=distance; offset=y; }
        }
        if (std::abs(offset)>0.01 && !result.side) result.side=offset>0 ? 1 : -1;
        if (!c.avoid && std::abs(offset)>0.01) {
            result.denial="avoid_not_permitted";
            return result;
        }
        if (result.knots.empty()) result.knots.push_back({band.first-ramp,0.});
        auto& previous=result.knots.back();
        const double gap=band.first-previous.s;
        if (rejoin && gap>=2.*ramp+0.2 && std::abs(last)>space::eps) {
            const double prior_s=previous.s;
            result.knots.push_back({prior_s+ramp,0.});
            result.knots.push_back({band.first-ramp,0.});
        } else if (gap>ramp && std::abs(last-offset)>space::eps) {
            const double begin=last==0. ? band.first-ramp : previous.s+ramp;
            result.knots.push_back({begin,last==0. ? last : offset});
        }
        result.knots.push_back({band.first,offset});
        result.knots.push_back({band.last,offset});
        last=offset;
    }
    if (!result.knots.empty()) {
        const auto end=result.knots.back();
        if (end.lateral!=0. && end.s>=p.terminal_s-0.1) {
            result.denial="return_not_demonstrated";
            return result;
        }
        if (end.s<p.terminal_s)
            result.knots.push_back({std::min(end.s+ramp,p.terminal_s),0.});
    }
    return result;
}

struct Offset { double y{}, derivative{}; };
Offset blend(double x,double start,double finish,double a,double b) {
    if (finish<=start) return {b,0.};
    const double t=std::clamp((x-start)/(finish-start),0.,1.);
    const double q=t*t*t*(10.+t*(-15.+6.*t));
    const double dq=30.*t*t*(1.-t)*(1.-t)/(finish-start);
    return {a+(b-a)*q,(b-a)*dq};
}
Offset value(const Curve& curve,double x) {
    const auto& k=curve.knots;
    if (k.empty() || x<k.front().s) return {};
    for (std::size_t i=1;i<k.size();++i)
        if (x<=k[i].s) return blend(x,k[i-1].s,k[i].s,k[i-1].lateral,k[i].lateral);
    return {k.back().lateral,0.};
}
} // namespace

std::vector<Curve> curves(const MotionProblem& p,const std::vector<Barrier>& barriers) {
    auto ordered=barriers;
    std::sort(ordered.begin(),ordered.end(),[](const Barrier& a,const Barrier& b){
        return std::tie(a.entry,a.exit,a.id)<std::tie(b.entry,b.exit,b.id);
    });
    const auto bands=allowed(p,ordered);
    if (bands.empty()) return {Curve{"reference",{},0,{}}};
    std::vector<Curve> result;
    for (int side:{0,-1,1}) {
        for (bool rejoin:{false,true}) {
            auto candidate=shape(p,bands,side,rejoin);
            const bool duplicate=std::any_of(result.begin(),result.end(),[&](const Curve& other) {
                return candidate.denial==other.denial && candidate.knots.size()==other.knots.size() &&
                    std::equal(candidate.knots.begin(),candidate.knots.end(),other.knots.begin(),
                        [](const Knot& a,const Knot& b){return a.s==b.s && a.lateral==b.lateral;});
            });
            if (!duplicate && result.size()<p.config.max_candidates) result.push_back(std::move(candidate));
        }
    }
    return result;
}

Check sample_path(const MotionProblem& problem,const Curve& curve,std::vector<Pose>& path) {
    if (!curve.denial.empty()) return {false,curve.denial};
    const auto& c=problem.constraints;
    const auto& w=problem.world;
    const double length=problem.terminal_s-c.station;
    if (length<=space::eps || length/problem.config.step_m>problem.config.max_points-1)
        return {false,"path_length_limit"};
    const auto count=std::max<std::size_t>(1,static_cast<std::size_t>(std::ceil(length/problem.config.step_m)));
    const auto start=value(curve,c.station);
    const double delta=c.lateral-start.y;
    const double derivative=std::tan(wrap(w.ego.pose.yaw-c.heading))-start.derivative;
    // Correct tracking error from the actual pose, without re-starting the
    // longitudinal ramp whenever a new observation arrives.
    // A passed vehicle leaving the rear view must not collapse the
    // remaining lateral manoeuvre into the generic pose-error correction.
    const bool returning=problem.intent==Intent::Overtake && curve.knots.empty();
    const double join=std::min(length,returning ?
        std::max(8.,5.5*std::sqrt(std::abs(delta))) :
        std::max(5.,4.*std::sqrt(std::abs(delta))));
    if (std::abs(delta)>0.75 && curve.side && !curve.knots.empty() &&
        curve.knots.front().s<c.station) return {false,"insufficient_entry_distance"};
    path.clear();
    path.reserve(count+1);
    path.push_back(w.ego.pose);
    for (std::size_t i=1;i<=count;++i) {
        const double ds=length*double(i)/count;
        const double s=c.station+ds;
        const auto ref=space::sample(w.route,s);
        auto offset=value(curve,s);
        if (problem.intent==Intent::Stop && curve.knots.empty() &&
            problem.terminal_s<w.route.samples.back().s && std::abs(delta)>0.01) {
            // A blocked manoeuvre needs a safe stop, not a forced return
            // across the road in the last metres. Integrate a monotone
            // cubic heading ramp. The inspector still checks every section.
            const double q=std::min(ds/join,1.);
            offset.y=delta+derivative*join*q*(1.-q*q+0.5*q*q*q);
            offset.derivative=derivative*(1.-3.*q*q+2.*q*q*q);
        } else if (ds<join) {
            const auto fade=blend(ds,0.,join,1.,0.);
            if (returning) {
                // Quintic Hermite interpolation of measured initial slope
                // with zero end slope and zero end curvatures.
                const double t=ds/join;
                const double h=t*(1.-t)*(1.-t)*(1.-t)*(1.+3.*t);
                const double dh=1.+t*t*(-18.+t*(32.-15.*t));
                offset.y+=fade.y*delta+h*join*derivative;
                offset.derivative+=fade.derivative*delta+dh*derivative;
            } else {
                offset.y+=fade.y*(delta+derivative*ds);
                offset.derivative+=fade.derivative*(delta+derivative*ds)+fade.y*derivative;
            }
        }
        const auto j=space::upstream(w.route,s);
        const auto& a=w.route.samples[j];
        const auto& b=w.route.samples[j+1];
        const double k=wrap(b.pose.yaw-a.pose.yaw)/(b.s-a.s);
        const double scale=1.-k*offset.y;
        if (scale<=0.01) return {false,"folded_reference"};
        auto pose=space::global(ref.pose,{0.,offset.y,std::atan2(offset.derivative,scale)});
        if (problem.terminal_s==w.route.samples.back().s) {
            const auto& end=w.route.samples.back().pose;
            const double q=blend(s,problem.terminal_s-4.,problem.terminal_s,0.,1.).y;
            pose.x+=q*(w.route.goal.x-end.x);
            pose.y+=q*(w.route.goal.y-end.y);
            pose.yaw=wrap(pose.yaw+q*wrap(w.route.goal.yaw-end.yaw));
        }
        if (!valid(pose)) return {false,"invalid_curve"};
        path.push_back(pose);
    }
    return {true,"sampled"};
}

// Anticipate a tightening limit using only current, finite map edges and
// actually observed surfaces. This is a longitudinal preparation bound, not
// an LD receipt. Current guard, sensor and LD limits still apply independently.
double preview_cap(const MotionProblem& problem, const Pose& pose, double station,
                   const std::vector<const Object*>& prior_walls) {
    const auto& w=problem.world;
    double cap=cruise(problem.config,w.vehicle);
    const BodySection front{w.ego.header.context.ego,pose,w.vehicle,0.};
    const auto& cfg=problem.config;
    auto prepare=[&](const Object& obj,bool remembered) {
        if (obj.dynamic) return;
        cap=std::min(cap,preview_protection(w,front,obj,cfg.protection));
        // A visible flank can grow towards us as a taper comes into view.
        // Start reducing speed at the yellow contour, before the instantaneous
        // protective cap becomes binding. This advice cannot raise that cap.
        const auto* t=space::track(w,obj.id);
        if (!remembered && (!t || !t->visible_fragment)) return;
        const auto v=space::relative(pose,obj.pose);
        const auto dx=space::projection_half(obj,pose.yaw);
        if (v.x+dx< -w.vehicle.rear || v.x-dx>w.vehicle.front+cfg.protection.front.back()) return;
        const auto dy=space::projection_half(obj,pose.yaw+1.5707963267948966);
        const auto gap=std::abs(v.y)-dy-(v.y>0. ? w.vehicle.left : w.vehicle.right);
        const auto& side=cfg.protection.side;
        if (gap<=side[1] || gap>=side[2]) return;
        const double advice=cruise(cfg,w.vehicle)*std::max(0.5,gap/side[2]);
        cap=std::min(cap,std::max(advice,w.ego.speed-0.5*cfg.max_accel*cfg.response_s));
    };
    for (const auto& obj:problem.constraints.objects) prepare(obj,false);
    // A clipped wall may be only partly visible on the next frame. Apply
    // the same preview to the occupied support retained by the sweep. It
    // must not disappear from the speed plan before its confirmed exit.
    for (const auto* obj:prior_walls) prepare(*obj,true);
    for (const auto& zone:w.zones) {
        if (!zone.enabled || station<zone.first_s || station>zone.last_s ||
            (zone.direction && zone.direction!=w.direction) ||
            (!zone.task_type.empty() && zone.task_type!=w.task_type) ||
            (!zone.vehicle_type.empty() && zone.vehicle_type!=w.vehicle_type)) continue;
        if (zone.kind==RuleKind::Dock) {
            for (const auto& e:w.dock_edges) {
                if (e.zone!=zone.id || !space::recent(w,e.header)) continue;
                const auto gap=space::segment_clearance(front,e.a,e.b,zone.dock_side);
                if (gap) {
                    auto permitted=dock_limit(std::max(0.,*gap-space::eps));
                    if (permitted) cap=std::min(cap,*permitted);
                }
            }
        }
        // A flank object can first appear inside the detector. Prepare to
        // meet its instantaneous speed limit at any point while in scope.
        if (zone.kind==RuleKind::ObsCheck && zone.speed_limit && *zone.speed_limit>0.)
            cap=std::min(cap,*zone.speed_limit);
    }
    return cap;
}

Check speed_profile(const MotionProblem& problem,const Curve& curve,const std::vector<Pose>& path,
                    std::vector<TimedPoint>& out,double merge_cap,const std::vector<const Object*>& prior_walls) {
    const auto& cfg=problem.config;
    const auto& w=problem.world;
    const auto& c=problem.constraints;
    if (path.size()<2 || path.size()>cfg.max_points) return {false,"path_sample_count"};
    const auto n=path.size();
    std::vector<double> ds(n),k(n),squared(n);
    double s=c.station,arc=0.;
    const auto horizon=std::max(6.,4.*cruise(cfg,w.vehicle));
    const double reserve=std::max(0.25,w.ego.speed);
    const auto tracking_target=[&](double limit) {
        // After a dock restart the launch cap in Motion limits acceleration
        // while tracking settles. Keep a separate steady-state reserve.
        if (!c.distances.empty() && limit>0.10 && limit<=0.30) return 0.96*limit;
        return (limit<=0.30 && c.distances.empty() ? 0.91 : 0.80)*limit;
    };
    double start_bound=space::inf;
    // A lane change squeezed into less than its nominal length gets
    // proportionally less speed. Keep the same time for steering and
    // settling, including a body length on the exit side.
    for (std::size_t i=1;i<curve.knots.size();++i) {
        const auto& a=curve.knots[i-1];
        const auto& b=curve.knots[i];
        const double span=b.s-a.s;
        if (span<=space::eps || span>=cfg.lane_change_m ||
            std::abs(b.lateral-a.lateral)<=space::eps) continue;
        const auto distance=std::max({0.,a.s-c.station-w.vehicle.front,
                                      c.station-b.s-w.vehicle.front-w.vehicle.rear});
        const auto advice=cruise(cfg,w.vehicle)*span/cfg.lane_change_m+0.25*distance;
        // A newly visible obstacle can introduce a much shorter ramp in a
        // single observation. Slew only this steering preference. Guard,
        // stopping, LD and curvature bounds below remain unconditional.
        const auto target=std::max(advice,w.ego.speed-0.5*cfg.max_accel*cfg.response_s);
        start_bound=std::min(start_bound,target*target);
    }
    for (std::size_t i=0;i<n;++i) {
        if (!valid(path[i])) return {false,"nonfinite_path"};
        if (i) {
            ds[i]=distance(path[i],path[i-1]);
            if (!(ds[i]>1e-7) || ds[i]>0.4) return {false,"path_sample_spacing"};
            k[i]=wrap(path[i].yaw-path[i-1].yaw)/ds[i];
            if (std::abs(k[i])>curvature_limit(w.vehicle)+space::eps)
                return {false,"kinematics"};
        }
        s=near(w.route,path[i],s,1.).s;
        const double limit=cap_at(w,c,s);
        const double cap=std::min({problem.cap,tracking_target(limit),cruise(cfg,w.vehicle)});
        arc+=ds[i];
        // A first control request may need a smooth join. The remainder
        // of the checked trajectory must actually settle to the speed of
        // the entering vehicle, never extrapolate that first request.
        const double prepared=std::min(cap,std::max(merge_cap,problem.cap-0.45*arc));
        squared[i]=prepared*prepared;
        if (arc<=horizon) {
            double next=cruise(cfg,w.vehicle);
            if (!c.objects.empty() || !prior_walls.empty() || !w.zones.empty())
                next=preview_cap(problem,path[i],s,prior_walls);
            if (limit>0.) next=std::min(next,limit);
            if (next<cruise(cfg,w.vehicle)) {
                // A possible future intrusion is approached cautiously.
                // This floor never raises a current or mandatory cap.
                const auto approach=std::max(0.012,tracking_target(next));
                // A linear approach bounds target steps even at tiny
                // speeds, where sqrt(v²+2as) is steep near a dock edge.
                const auto preview_bound=approach+0.32*std::max(0.,arc-reserve);
                start_bound=std::min(start_bound,preview_bound*preview_bound);
            }
        }
        if (i && std::abs(k[i])>space::eps) {
            squared[i]=std::min(squared[i],cfg.lateral_accel/std::abs(k[i]));
            squared[i-1]=std::min(squared[i-1],cfg.lateral_accel/std::abs(k[i]));
        }
    }
    const double decel=std::min(w.vehicle.brake_mps2,acceleration(cfg)+0.20);
    double remaining=0.;
    squared.back()=0.;
    for (std::size_t i=n-1;i>0;--i) {
        remaining+=ds[i];
        // Creep ends at the last *verifiable* step, before the nominal
        // distance budget reaches zero. Decelerate for that tolerance too.
        // A generic 5 cm terminal ramp leaves too much speed at the instant
        // the last safe step is withdrawn. Do not change the travel limit.
        const auto tail=problem.intent==Intent::Creep ?
            std::max(0.05,cfg.goal_tolerance_m) : 0.05;
        const double approach=std::max(0.01,0.6*(remaining-tail));
        squared[i-1]=std::min({squared[i-1],squared[i]+2.*decel*ds[i],approach*approach});
    }
    const double launch=w.ego.speed+acceleration(cfg)*cfg.response_s;
    squared[0]=std::min({squared[0],launch*launch,start_bound});
    const auto forward=[&](){
        for (std::size_t i=1;i<n;++i)
            squared[i]=std::min(squared[i],squared[i-1]+2.*acceleration(cfg)*ds[i]);
    };
    forward();
    // Project squared speeds downward only. A hard zero cannot be resurrected
    // by smoothing or by a minimum restart target.
    for (unsigned iteration=0;iteration<20;++iteration) {
        bool changed=false;
        for (std::size_t i=1;i+1<n;++i) {
            const double before=(squared[i]-squared[i-1])/(2.*ds[i]);
            const double after=(squared[i+1]-squared[i])/(2.*ds[i+1]);
            const auto sum=std::sqrt(squared[i])+std::sqrt(squared[i+1]);
            if (sum<space::eps) return {false,"interior_zero_cap"};
            const double limit=0.96*cfg.max_jerk*2.*ds[i+1]/sum;
            if (before-after>limit) {
                const auto correction=2.*(before-after-limit)/(1./ds[i]+1./ds[i+1]);
                squared[i]=std::max(0.,squared[i]-correction);
                changed=true;
            } else if (after-before>limit) {
                const auto excess=after-before-limit;
                squared[i-1]=std::max(0.,squared[i-1]-ds[i]*excess);
                squared[i+1]=std::max(0.,squared[i+1]-ds[i+1]*excess);
                changed=true;
            }
        }
        if (!changed) break;
        for (std::size_t i=n-1;i>0;--i)
            squared[i-1]=std::min(squared[i-1],squared[i]+2.*decel*ds[i]);
        forward();
    }
    out.clear();
    out.reserve(n);
    for (std::size_t i=0;i<n;++i) {
        const double v=std::sqrt(squared[i]);
        if (i+1<n && v<=0.) return {false,"interior_zero_cap"};
        double a=0.,t=0.;
        if (i) {
            const double dt=2.*ds[i]/(v+out.back().speed);
            t=out.back().seconds+dt;
            a=(v-out.back().speed)/dt;
        }
        out.push_back({path[i],t,v,a,k[i],1});
    }
    return {true,"timed"};
}

void score(CandidateScore& score,const MotionProblem& problem,const MotionResult& m,
           const std::vector<TimedPoint>& previous,int previous_side) {
    const auto& cfg=problem.config;
    const auto& w=problem.world;
    double gap=space::inf;
    double sum=0.;
    std::size_t overlaps=0,prior=0;
    for (std::size_t i=0;i<m.timed.size();++i) {
        const auto& pt=m.timed[i];
        if (i) {
            score.length+=distance(pt.pose,m.timed[i-1].pose);
            score.roughness+=std::abs(pt.curvature-m.timed[i-1].curvature);
        }
        if (i%4) continue;
        if (!problem.constraints.objects.empty()) {
            const auto ego=space::box({w.permission.context.ego,pt.pose,w.vehicle,0.});
            for (const auto& obj:problem.constraints.objects) {
                const auto d=obj.dynamic ? space::separation(ego,forecast(w,obj,pt.seconds)) :
                                           space::separation(ego,obj);
                gap=std::min(gap,d);
            }
        }
        if (!previous.empty()) {
            while (prior+1<previous.size() &&
                   distance(previous[prior+1].pose,pt.pose)<distance(previous[prior].pose,pt.pose))
                ++prior;
            if (prior+1<previous.size()) {
                sum+=distance(previous[prior].pose,pt.pose);
                ++overlaps;
            }
        }
    }
    score.clearance=std::isfinite(gap) ? 1./std::max(0.01,gap) : 0.;
    score.history=overlaps ? sum/overlaps : 0.;
    score.switch_cost=previous_side && score.side && previous_side!=score.side ? 1. : 0.;
    score.total=cfg.weights[0]*score.clearance + cfg.weights[1]*score.length +
                cfg.weights[2]*score.roughness + cfg.weights[3]*score.history +
                cfg.weights[4]*score.switch_cost;
}

void project_execution(MotionResult& m,bool stationary) {
    m.trajectory.points.clear();
    m.trajectory.points.reserve(m.timed.size());
    for (const auto& p:m.timed) m.trajectory.points.push_back({p.pose,p.speed});
    // C1 projects onto a non-degenerate geometric reference even for a
    // measured stationary hold. This anchor is not a physical displacement.
    if (stationary && m.trajectory.points.size()==2)
        m.trajectory.points[1].pose=space::global(m.trajectory.points[0].pose,{0.1,0.,0.});
}
} // namespace p2::product::motion_detail
