// 离线对照 P1 闭环多边形。读取查询点和带重复尾点的矩形，无 ROS 依赖。
#include <iostream>
#include <vector>
#include <geo_lib/geo_ulti.h>

int main() {
    double x, y;
    while (std::cin >> x >> y) {
        std::vector<Geolib::Point> ring;
        for (int i = 0; i < 5; ++i) {
            double a, b;
            if (!(std::cin >> a >> b)) return 2;
            ring.emplace_back(a,b);
        }
        if (ring.front().x != ring.back().x || ring.front().y != ring.back().y) return 3;
        std::cout << Geolib::isInPolygonClose(Geolib::Point(x,y),ring) << '\n';
    }
    return std::cin.eof() ? 0 : 4;
}
